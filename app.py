"""موقع صور المناسبة: رابط واحد ثابت، وباركود واحد ثابت، ومجلد درايف واحد.

الضيف يفتح الرابط، يرفع سيلفي، ويشوف صوره هو بس.
المصوّر: يرفع الصور على مجلد درايف، ويضغط «فهرسة» من لوحة التحكم.

التشغيل المحلي:   python app.py
على السيرفر:      gunicorn -w 1 -k gthread --threads 8 -t 300 app:app
"""
import base64
import gc
import hashlib
import hmac
import io
import os
import secrets
import threading
import time
import zipfile

import cv2
import numpy as np
import qrcode
from flask import (Flask, abort, jsonify, make_response, redirect,
                   render_template, request, send_file, session, url_for)
from werkzeug.middleware.proxy_fix import ProxyFix

import persist
from db import DB
from faceengine import FaceEngine, cosine, decode_image
from sources import SourceError, make_source

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.environ.get("DATA_DIR") or os.path.join(BASE_DIR, "data")
THUMB_DIR = os.path.join(DATA_DIR, "thumbs")
DEFAULT_THRESHOLD = float(os.environ.get("MATCH_THRESHOLD", "0.40"))
MAX_UPLOAD = 12 * 1024 * 1024
GUEST_SESSION_TTL = 6 * 3600
GUEST_COOKIE = "ef_gid"          # معرّف متصفح الضيف: الحد يُحسب عليه لا على IP القاعة
MATCH_PER_BROWSER = int(os.environ.get("MATCH_PER_BROWSER", "12"))
MATCH_PER_IP = int(os.environ.get("MATCH_PER_IP", "180"))
LOGIN_PER_IP = int(os.environ.get("LOGIN_PER_IP", "10"))
THUMB_MAX_SIDE = 720
BRAND = "Milad M.Hussein"
SITE_ID = "site"          # الموقع واحد: لا أحداث متعددة
SITE_NAME = os.environ.get("SITE_NAME", "صور المناسبة")

os.makedirs(THUMB_DIR, exist_ok=True)

# على استضافة بلا قرص دائم: أعِد الفهرس المحفوظ قبل فتح قاعدة البيانات
persist.restore(DATA_DIR)

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY") or secrets.token_hex(32)
app.config["MAX_CONTENT_LENGTH"] = MAX_UPLOAD
app.config["JSON_AS_ASCII"] = False
# كوكي الجلسة: لا تُقرأ من جافاسكربت، ولا تُرسل عبر http، ولا مع طلبات موقع آخر
app.config["SESSION_COOKIE_SECURE"] = os.environ.get("SESSION_COOKIE_SECURE", "1") != "0"
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["PREFERRED_URL_SCHEME"] = "https"
# يعمل خلف نفق أو بروكسي HTTPS
app.wsgi_app = ProxyFix(app.wsgi_app, x_proto=1, x_host=1, x_for=1)


@app.after_request
def _security_headers(resp):
    resp.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
    resp.headers.setdefault("X-Frame-Options", "DENY")
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("Referrer-Policy", "no-referrer")
    resp.headers.setdefault("Permissions-Policy", "camera=(self), microphone=(), geolocation=()")
    resp.headers.setdefault(
        "Content-Security-Policy",
        "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
        "script-src 'self'; connect-src 'self'; frame-ancestors 'none'; "
        "base-uri 'none'; form-action 'self'",
    )
    return resp


def csrf_token():
    if "csrf" not in session:
        session["csrf"] = secrets.token_urlsafe(24)
    return session["csrf"]


app.jinja_env.globals["csrf_token"] = csrf_token


def csrf_ok():
    have = session.get("csrf")
    sent = request.form.get("csrf") or request.headers.get("X-CSRF-Token")
    return bool(have and sent and secrets.compare_digest(str(have), str(sent)))

db = DB(os.path.join(DATA_DIR, "eventface.sqlite3"))

ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD") or ""
if not ADMIN_PASSWORD:
    ADMIN_PASSWORD = secrets.token_urlsafe(9)
    print("[eventface] ADMIN_PASSWORD غير مضبوط — كلمة السر المؤقتة: %s" % ADMIN_PASSWORD)

_engine = None
_engine_lock = threading.Lock()


def engine():
    global _engine
    if _engine is None:
        with _engine_lock:
            if _engine is None:
                _engine = FaceEngine()
    return _engine


# --------------------------------------------------------------------------- #
# أدوات
# --------------------------------------------------------------------------- #
def thumb_path(photo_id):
    d = os.path.join(THUMB_DIR, SITE_ID)
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, "%d.jpg" % photo_id)


def _trim_memory():
    """يعيد الذاكرة المحرّرة إلى النظام بدل احتجازها."""
    try:
        import ctypes
        ctypes.CDLL("libc.so.6").malloc_trim(0)
    except Exception:
        pass


def write_thumb(photo_id, bgr):
    h, w = bgr.shape[:2]
    scale = min(1.0, float(THUMB_MAX_SIDE) / float(max(h, w)))
    if scale < 1.0:
        bgr = cv2.resize(bgr, (max(1, int(w * scale)), max(1, int(h * scale))), interpolation=cv2.INTER_AREA)
    ok, buf = cv2.imencode(".jpg", bgr, [int(cv2.IMWRITE_JPEG_QUALITY), 82])
    if ok:
        with open(thumb_path(photo_id), "wb") as fh:
            fh.write(buf.tobytes())


def site():
    return db.get_event(SITE_ID)


def source_for_site(ev):
    return make_source(ev["source_kind"], ev["source_ref"])


def public_url():
    base = os.environ.get("PUBLIC_BASE_URL", "").rstrip("/")
    if base:
        return base + "/"
    return url_for("home", _external=True)


_index_lock = threading.Lock()


def _index_signature():
    """بصمة محتوى الفهرس: تتغيّر فقط حين تدخل صورة أو تخرج أو تتغيّر وجوهها."""
    with db._conn() as c:
        rows = c.execute("SELECT id, source_id, n_faces, status FROM photos WHERE event_id=? ORDER BY id",
                         (SITE_ID,)).fetchall()
        nf = c.execute("SELECT COUNT(*) FROM faces WHERE event_id=?", (SITE_ID,)).fetchone()[0]
    h = hashlib.sha256()
    for r in rows:
        h.update(("%s|%s|%s|%s\n" % (r["id"], r["source_id"], r["n_faces"], r["status"])).encode())
    h.update(("faces=%d" % nf).encode())
    return h.hexdigest()


def index_site(force=False):
    """يفهرس صور المجلد المضبوط. خيط واحد، وواحد في كل مرة."""
    if not _index_lock.acquire(blocking=False):
        return None
    job_id = None
    try:
        ev = site()
        if not ev:
            return None
        job_id = db.create_job(SITE_ID)
        try:
            src = source_for_site(ev)
            refs = src.list_photos()
        except SourceError as exc:
            db.finish_job(job_id, "error", str(exc))
            return job_id
        db.update_job(job_id, total=len(refs))
        eng = engine()
        done = faces_total = skipped = errors = 0
        seen = set()
        for ref in refs:
            seen.add(ref.source_id)
            if not force and db.photo_status(SITE_ID, ref.source_id) == "ok":
                skipped += 1
                done += 1
                db.update_job(job_id, done=done, skipped=skipped)
                continue
            try:
                data = src.open_for_index(ref.source_id)
                img = decode_image(data)
                if img is None:
                    raise ValueError("صيغة غير مدعومة أو ملف تالف")
                found = eng.detect(img)
                pairs = [(f, eng.embed(img, f)) for f in found]
                pid = db.upsert_photo(SITE_ID, ref.source_id, ref.name,
                                      img.shape[1], img.shape[0], len(found))
                db.replace_faces(pid, SITE_ID, pairs)
                write_thumb(pid, img)
                faces_total += len(pairs)
            except Exception as exc:  # صورة تالفة واحدة لا توقف الفهرسة
                errors += 1
                db.upsert_photo(SITE_ID, ref.source_id, ref.name, 0, 0, 0,
                                status="error", error=str(exc)[:300])
            done += 1
            db.update_job(job_id, done=done, faces=faces_total, skipped=skipped, errors=errors)
        pruned = db.prune_photos(SITE_ID, seen)
        db.finish_job(job_id, "done")
        # الأرشيف يُبنى ويُرفع: لا نحفظ إلا إذا تغيّر محتوى الفهرس فعلاً
        try:
            sig = _index_signature()
            if sig != db.get_setting("index_sig"):
                persist.save(DATA_DIR)
                db.set_setting("index_sig", sig)
        except Exception as exc:
            print("[eventface] تعذّر حفظ الأرشيف: %s" % exc, flush=True)
        gc.collect()
        _trim_memory()
        return job_id
    finally:
        _index_lock.release()


_attempts = {}
_attempts_lock = threading.Lock()


def allow_attempt(ip, limit=60, window=3600, bucket="default"):
    """حدّ محاولات لكل عنوان IP لكل نوع طلب."""
    now = time.time()
    key = (bucket, ip)
    with _attempts_lock:
        hits = [t for t in _attempts.get(key, []) if now - t < window]
        if len(hits) >= limit:
            _attempts[key] = hits
            return False
        hits.append(now)
        _attempts[key] = hits
        return True


def _guest_id():
    """معرّف المتصفح من الكوكي، أو نص فارغ إذا ما موجود."""
    return (request.cookies.get(GUEST_COOKIE) or "").strip()[:64]


def _new_guest_id():
    return secrets.token_urlsafe(12)


def _set_guest_cookie(resp):
    """يضيف كوكي معرّف الضيف إن ما كان موجوداً. يقبل رداً عادياً أو (رد، رمز حالة)."""
    if _guest_id():
        return resp
    out = make_response(resp)
    out.set_cookie(GUEST_COOKIE, _new_guest_id(), max_age=180 * 24 * 3600,
                   secure=True, httponly=True, samesite="Lax")
    return out


# --------------------------------------------------------------------------- #
# صفحات الضيف
# --------------------------------------------------------------------------- #
@app.get("/")
def home():
    ev = site()
    if not ev:
        resp = make_response(render_template("setup.html", brand=BRAND))
    else:
        resp = make_response(render_template("guest.html", event=ev, brand=BRAND))
    return _set_guest_cookie(resp)


@app.get("/qr")
def qr_page():
    ev = site() or {"name": SITE_NAME}
    return render_template("qr.html", event=ev, brand=BRAND, url=public_url())


@app.get("/qr.png")
def qr_png():
    img = qrcode.make(public_url(), box_size=10, border=2)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    return send_file(buf, mimetype="image/png", max_age=3600)


# --------------------------------------------------------------------------- #
# البحث
# --------------------------------------------------------------------------- #
def _do_match(ev):
    ip = request.headers.get("X-Forwarded-For", request.remote_addr or "?").split(",")[0].strip()
    gid = _guest_id()
    # سقف عالٍ لعنوان IP واحد: القاعة كلها على واي فاي واحد
    if not allow_attempt(ip, limit=MATCH_PER_IP, window=60, bucket="match_ip"):
        return jsonify({"ok": False, "error": "rate",
                        "message": "محاولات كثيرة على نفس الشبكة. انتظر نصف دقيقة ثم أعد المحاولة."}), 429
    # حد لكل متصفح: يمنع شخصاً واحداً من لفّ الطلبات
    if gid and not allow_attempt(gid, limit=MATCH_PER_BROWSER, window=60, bucket="match_gid"):
        return jsonify({"ok": False, "error": "rate",
                        "message": "محاولات كثيرة. انتظر قليلاً ثم أعد المحاولة."}), 429
    file = request.files.get("selfie")
    if file is None:
        return jsonify({"ok": False, "error": "no_file", "message": "لم تصل صورة"}), 400
    data = file.read()
    if not data:
        return jsonify({"ok": False, "error": "empty", "message": "الصورة فارغة"}), 400
    img = decode_image(data)
    if img is None:
        return jsonify({"ok": False, "error": "decode",
                        "message": "تعذر قراءة الصورة. جرّب صورة أصغر أو أوضح."}), 400
    h, w = img.shape[:2]
    if max(h, w) > 1600:
        scale = 1600.0 / float(max(h, w))
        img = cv2.resize(img, (max(1, int(round(w * scale))), max(1, int(round(h * scale)))),
                         interpolation=cv2.INTER_AREA)

    eng = engine()
    faces = eng.detect(img)
    if not faces:
        return jsonify({"ok": True, "count": 0, "reason": "no_face",
                        "message": "لم نجد وجهاً واضحاً في الصورة. جرّب صورة أقرب وبإضاءة أفضل."})
    faces.sort(key=lambda f: f.area, reverse=True)
    query = eng.embed(img, faces[0])

    pids, mat, _boxes = db.event_embeddings(SITE_ID)
    if len(pids) == 0:
        return jsonify({"ok": True, "count": 0, "reason": "empty",
                        "message": "الصور لسه ما انفهرست. جرّب بعد قليل."})

    sims = cosine(query, mat)
    best = {}
    for pid, s in zip(pids, sims):
        s = float(s)
        if s > best.get(pid, -2.0):
            best[pid] = s

    threshold = float(ev["threshold"])
    hits = [(pid, s) for pid, s in best.items() if s >= threshold]
    hits.sort(key=lambda x: -x[1])

    photo_ids = [pid for pid, _ in hits]
    token = _make_token(photo_ids)

    photos = db.photos_by_ids(photo_ids)
    items = []
    for pid, score in hits:
        p = photos.get(pid)
        if not p:
            continue
        items.append({"id": pid,
                      "thumb": url_for("serve_thumb", token=token, photo_id=pid),
                      "download": url_for("serve_download", token=token, photo_id=pid),
                      "score": round(score, 4)})
    return jsonify({"ok": True, "count": len(items), "token": token, "photos": items,
                    "zip": url_for("serve_zip", token=token) if items else None,
                    "faces_in_selfie": len(faces),
                    "best_score": round(max(best.values()), 4) if best else None,
                    "threshold": threshold})


@app.post("/api/match")
def api_match():
    ev = site()
    if not ev:
        return jsonify({"ok": False, "error": "not_ready",
                        "message": "الموقع لسه ما تجهّز."}), 503
    return _set_guest_cookie(_do_match(ev))


@app.post("/api/e/<event_id>/match")
def api_match_legacy(event_id):
    ev = site()
    if not ev:
        return jsonify({"ok": False, "error": "not_ready", "message": "الموقع لسه ما تجهّز."}), 503
    return _do_match(ev)


def _sign_key():
    return app.secret_key.encode() if isinstance(app.secret_key, str) else app.secret_key


def _make_token(photo_ids, ttl=GUEST_SESSION_TTL):
    """رمز تحميل بلا حالة: أرقام الصور + وقت الانتهاء + توقيع."""
    exp = int(time.time()) + int(ttl)
    raw = "%s.%d" % (",".join(str(int(i)) for i in photo_ids), exp)
    sig = hmac.new(_sign_key(), raw.encode(), hashlib.sha256).digest()
    return (base64.urlsafe_b64encode(raw.encode()).decode().rstrip("=") + "." +
            base64.urlsafe_b64encode(sig).decode().rstrip("="))


def _read_token(token):
    """يتحقق من التوقيع والانتهاء. يعمل بعد إعادة التشغيل والسكون."""
    try:
        p, s = token.split(".", 1)
        raw = base64.urlsafe_b64decode(p + "=" * (-len(p) % 4)).decode()
        sig = base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))
        if not hmac.compare_digest(sig, hmac.new(_sign_key(), raw.encode(), hashlib.sha256).digest()):
            return None
        ids_s, exp_s = raw.rsplit(".", 1)
        if int(exp_s) < time.time():
            return None
        return {"photo_ids": [int(x) for x in ids_s.split(",") if x], "expires": int(exp_s)}
    except Exception:
        return None


def _session_photos(token):
    sess = _read_token(token)
    if not sess:
        abort(410)
    return sess


@app.get("/p/<token>/<int:photo_id>")
def serve_thumb(token, photo_id):
    sess = _session_photos(token)
    if photo_id not in sess["photo_ids"]:
        abort(403)
    ev = site()
    p = db.photo(photo_id)
    if not ev or not p:
        abort(404)
    path = thumb_path(photo_id)
    if not os.path.exists(path):
        img = decode_image(source_for_site(ev).open_for_index(p["source_id"]))
        if img is None:
            abort(502)
        write_thumb(photo_id, img)
    return send_file(path, mimetype="image/jpeg", max_age=86400)


@app.get("/p/<token>/<int:photo_id>/download")
def serve_download(token, photo_id):
    sess = _session_photos(token)
    if photo_id not in sess["photo_ids"]:
        abort(403)
    ev = site()
    p = db.photo(photo_id)
    if not ev or not p:
        abort(404)
    data = source_for_site(ev).open(p["source_id"])
    return send_file(io.BytesIO(data), mimetype="application/octet-stream",
                     as_attachment=True, download_name="photo-%d.jpg" % photo_id,
                     max_age=0)


@app.get("/p/<token>/zip")
def serve_zip(token):
    sess = _session_photos(token)
    ev = site()
    if not ev:
        abort(404)
    photos = db.photos_by_ids(sess["photo_ids"])
    src = source_for_site(ev)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_STORED, allowZip64=True) as zf:
        used = set()
        for pid in sess["photo_ids"]:
            p = photos.get(pid)
            if not p:
                continue
            try:
                data = src.open(p["source_id"])
            except SourceError:
                continue
            name = "photo-%d.jpg" % pid
            base, ext = os.path.splitext(name)
            candidate, i = name, 1
            while candidate in used:
                candidate = "%s-%d%s" % (base, i, ext)
                i += 1
            used.add(candidate)
            zf.writestr(candidate, data)
    buf.seek(0)
    return send_file(buf, mimetype="application/zip", as_attachment=True,
                     download_name="my-photos.zip", max_age=0)


# --------------------------------------------------------------------------- #
# لوحة التحكم
# --------------------------------------------------------------------------- #
@app.get("/admin/login")
def admin_login():
    return render_template("login.html", brand=BRAND, error=None)


@app.post("/admin/login")
def admin_login_post():
    ip = request.headers.get("X-Forwarded-For", request.remote_addr or "?").split(",")[0].strip()
    if not allow_attempt(ip, limit=LOGIN_PER_IP, window=60, bucket="login"):
        return render_template("login.html", brand=BRAND,
                               error="محاولات كثيرة. انتظر دقيقة ثم أعد المحاولة."), 429
    if not csrf_ok():
        return render_template("login.html", brand=BRAND,
                               error="انتهت الصفحة، أعد تحميلها وحاول مرة ثانية."), 400
    if secrets.compare_digest(request.form.get("password", ""), ADMIN_PASSWORD):
        session["admin"] = True
        session.pop("csrf", None)
        return redirect(url_for("admin_home"))
    return render_template("login.html", brand=BRAND, error="كلمة السر غير صحيحة"), 401


@app.post("/admin/logout")
def admin_logout():
    if not csrf_ok():
        abort(400)
    session.pop("admin", None)
    return redirect(url_for("admin_login"))


def admin_required(fn):
    def wrapper(*a, **kw):
        if not session.get("admin"):
            return redirect(url_for("admin_login"))
        return fn(*a, **kw)
    wrapper.__name__ = fn.__name__
    return wrapper


def _admin_page(error=None):
    ev = site()
    return render_template("admin.html", brand=BRAND, event=ev, url=public_url(),
                           job=db.latest_job(SITE_ID), default_threshold=DEFAULT_THRESHOLD,
                           site_name=SITE_NAME, error=error,
                           photo_count=(db.count_photos(SITE_ID) if ev else 0),
                           face_count=(db.count_faces(SITE_ID) if ev else 0))


@app.get("/admin")
@admin_required
def admin_home():
    return _admin_page()


@app.post("/admin/folder")
@admin_required
def admin_set_folder():
    """يحفظ رابط المجلد. لا يغيّر رابط الضيف ولا الباركود أبداً."""
    if not csrf_ok():
        abort(400)
    ref = (request.form.get("ref") or "").strip()
    kind = (request.form.get("kind") or "drive").strip()
    name = (request.form.get("name") or SITE_NAME).strip() or SITE_NAME
    try:
        threshold = float(request.form.get("threshold") or DEFAULT_THRESHOLD)
    except ValueError:
        threshold = DEFAULT_THRESHOLD
    if not ref:
        return _admin_page(error="حط رابط مجلد درايف أول."), 400
    try:
        src = make_source(kind, ref)
        src.list_photos()          # تحقق فوري: هل المجلد مقروء وفيه صور؟
    except SourceError as exc:
        return _admin_page(error=str(exc)), 400
    ev = site()
    if ev:
        db.update_site(SITE_ID, name, kind, ref, threshold)
    else:
        db.create_event(SITE_ID, name, kind, ref, threshold)
    return redirect(url_for("admin_home"))


@app.post("/admin/index")
@admin_required
def admin_index():
    if not csrf_ok():
        abort(400)
    ev = site()
    if not ev:
        return jsonify({"ok": False, "error": "no_folder",
                        "message": "حط رابط المجلد أول."}), 400
    if _index_lock.locked():
        return jsonify({"ok": False, "error": "busy", "message": "هناك فهرسة تعمل الآن"}), 409
    force = request.form.get("force") == "1"
    threading.Thread(target=index_site, args=(force,), daemon=True).start()
    return jsonify({"ok": True})


@app.get("/api/admin/status")
@admin_required
def admin_status():
    return jsonify({"job": db.latest_job(SITE_ID), "event": site(),
                    "photos": db.count_photos(SITE_ID), "faces": db.count_faces(SITE_ID)})


@app.post("/admin/threshold")
@admin_required
def admin_threshold():
    if not csrf_ok():
        abort(400)
    ev = site()
    if ev:
        try:
            db.set_threshold(SITE_ID, float(request.form.get("threshold")))
        except (TypeError, ValueError):
            pass
    return redirect(url_for("admin_home"))


@app.get("/healthz")
def healthz():
    # عام: لا يكشف عدد الصور أو الوجوه أو أي تفاصيل عن الموقع
    return jsonify({"ok": True})


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8000"))
    app.run(host="0.0.0.0", port=port, threaded=True)
