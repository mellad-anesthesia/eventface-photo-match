"""مصادر الصور: مجلد على القرص، أو مجلد Google Drive عام.

مجلد درايف هنا يُقرأ **بدون أي مفتاح أو تسجيل**: يكفي أن يكون المجلد مشاركاً
بصلاحية «أي شخص لديه الرابط»، ونقرأ قائمته من صفحة العرض المدمجة التي تقدّمها
جوجل، وننزّل الصور من نقاط الوصول العامة.

- القائمة:  https://drive.google.com/embeddedfolderview?id=<ID>#list
- صورة مصغّرة/للفهرسة: https://lh3.googleusercontent.com/d/<ID>=s1600
- الأصل للتحميل:        https://drive.google.com/uc?export=download&id=<ID>
"""
import html as html_mod
import io
import json
import os
import re
import urllib.parse

IMAGE_EXT = (".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff")
FOLDER_ID_RE = re.compile(r"(?:folders/|id=)([A-Za-z0-9_-]{10,})")
ENTRY_RE = re.compile(r'<div class="flip-entry"[^>]*id="entry-([A-Za-z0-9_-]+)"(.*?)</div>\s*</div>\s*</div>', re.S)
HREF_RE = re.compile(r'<a href="(https://drive\.google\.com/[^"]+)"')
TITLE_RE = re.compile(r'flip-entry-title">([^<]*)<')

LIST_URL = "https://drive.google.com/embeddedfolderview?id=%s#list"
THUMB_URL = "https://lh3.googleusercontent.com/d/%s=s%s"
ORIGINAL_URL = "https://drive.google.com/uc?export=download&id=%s"
ORIGINAL_URL_2 = "https://drive.usercontent.google.com/download?id=%s&export=download&confirm=t"

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0 Safari/537.36")



# --------------------------------------------------------------------------- #
# حساب خدمة جوجل: قراءة مجلد خاص بلا مشاركة عامة
# --------------------------------------------------------------------------- #
SA_SCOPES = ["https://www.googleapis.com/auth/drive.readonly"]
FOLDER_MIME = "application/vnd.google-apps.folder"


def service_account_info():
    """يقرأ مفتاح حساب الخدمة من متغير البيئة (JSON في سطر) أو من ملف."""
    raw = (os.environ.get("GOOGLE_SERVICE_ACCOUNT_JSON") or "").strip()
    if raw:
        try:
            return json.loads(raw)
        except Exception as exc:
            print("[drive] مفتاح حساب الخدمة غير صالح:", exc, flush=True)
            return None
    path = (os.environ.get("GOOGLE_SERVICE_ACCOUNT_FILE") or "").strip()
    if path and os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as fh:
                return json.load(fh)
        except Exception as exc:
            print("[drive] تعذّر قراءة ملف حساب الخدمة:", exc, flush=True)
            return None
    return None


def gas_bridge_config():
    """عنوان جسر Apps Script ومفتاحه، إن كانا مضبوطين في البيئة."""
    url = (os.environ.get("GAS_URL") or "").strip()
    token = (os.environ.get("GAS_TOKEN") or "").strip()
    if url and token:
        return url, token
    return None, None


def build_drive_service():
    """يبني عميل Drive API من حساب الخدمة، أو None إذا ما فيه مفتاح."""
    info = service_account_info()
    if not info:
        return None
    try:
        from google.oauth2 import service_account
        from googleapiclient.discovery import build
        creds = service_account.Credentials.from_service_account_info(info, scopes=SA_SCOPES)
        return build("drive", "v3", credentials=creds, cache_discovery=False)
    except Exception as exc:
        print("[drive] تعذّر تهيئة حساب الخدمة:", exc, flush=True)
        return None


class SourceError(Exception):
    pass


class PhotoRef:
    __slots__ = ("source_id", "name", "size", "mtime")

    def __init__(self, source_id, name, size=0, mtime=""):
        self.source_id = source_id
        self.name = name
        self.size = size
        self.mtime = mtime


def folder_id_from_url(value):
    """يقبل رابط مجلد درايف أو المعرّف نفسه."""
    value = (value or "").strip()
    if not value:
        raise SourceError("رابط مجلد درايف فارغ")
    if "/" not in value and " " not in value:
        return value
    m = FOLDER_ID_RE.search(value)
    if not m:
        raise SourceError("لم أستخرج معرّف المجلد من الرابط: %s" % value[:120])
    return m.group(1)


def _is_image(name):
    return name.lower().endswith(IMAGE_EXT)


def parse_listing(page_html):
    """يستخرج من صفحة العرض: [(id, name, is_folder)] بالترتيب."""
    out = []
    for chunk in page_html.split('<div class="flip-entry"')[1:]:
        m = re.search(r'id="entry-([A-Za-z0-9_-]+)"', chunk)
        if not m:
            continue
        fid = m.group(1)
        href_m = HREF_RE.search(chunk)
        href = href_m.group(1) if href_m else ""
        title_m = TITLE_RE.search(chunk)
        name = html_mod.unescape(title_m.group(1)).strip() if title_m else fid
        out.append((fid, name, "/folders/" in href))
    if not out:  # احتياط: بعض الصفحات تختلف قليلاً
        for fid in re.findall(r'id="entry-([A-Za-z0-9_-]+)"', page_html):
            out.append((fid, fid, False))
    return out


class LocalFolderSource:
    kind = "local"

    def __init__(self, path):
        self.path = os.path.abspath(os.path.expanduser(path))
        if not os.path.isdir(self.path):
            raise SourceError("المجلد غير موجود: %s" % self.path)

    def list_photos(self):
        refs = []
        for root, dirs, files in os.walk(self.path):
            dirs.sort()
            for name in sorted(files):
                if name.startswith(".") or not _is_image(name):
                    continue
                full = os.path.join(root, name)
                rel = os.path.relpath(full, self.path).replace(os.sep, "/")
                try:
                    st = os.stat(full)
                    refs.append(PhotoRef(rel, name, st.st_size, str(int(st.st_mtime))))
                except OSError:
                    continue
        return refs

    def open(self, source_id):
        with open(os.path.join(self.path, source_id), "rb") as fh:
            return fh.read()

    def open_for_index(self, source_id, max_side=1600):
        return self.open(source_id)


class DriveFolderSource:
    """مجلد درايف عام: بدون مفتاح، بدون OAuth، بدون حساب خدمة."""

    kind = "drive"
    MAX_ENTRIES = 1000  # سقف صفحة العرض المدمجة

    def __init__(self, folder_ref, session=None, max_depth=2):
        self.folder_id = folder_id_from_url(folder_ref)
        self._session = session
        self.max_depth = max_depth
        self.truncated = False
        self._gas_url, self._gas_token = (gas_bridge_config()
                                         if session is None else (None, None))
        self._svc = (build_drive_service()
                     if session is None and not self._gas_url else None)
        self.authenticated = bool(self._gas_url) or self._svc is not None

    # ---------- شبكة ----------
    def _get(self, url, params=None, timeout=60, stream=False):
        if self._session is not None:  # حقن جلسة للاختبار
            return self._session.get(url, params=params, timeout=timeout)
        import requests
        return requests.get(url, params=params, timeout=timeout, stream=stream,
                            headers={"User-Agent": UA})

    def _listing_html(self, folder_id):
        r = self._get(LIST_URL % urllib.parse.quote(folder_id), timeout=45)
        if r.status_code == 404:
            raise SourceError("مجلد درايف غير موجود أو غير مشارك (404). تأكد أن المشاركة: "
                              "أي شخص لديه الرابط.")
        if r.status_code != 200:
            raise SourceError("تعذر قراءة مجلد درايف (%s)" % r.status_code)
        return r.text

    # ---------- القائمة ----------
    def list_photos(self):
        if self._gas_url:
            return self._list_bridge()
        if self._svc is not None:
            return self._list_authenticated()
        refs, seen_folders = [], set()

        def walk(folder_id, depth):
            if depth > self.max_depth or folder_id in seen_folders:
                return
            seen_folders.add(folder_id)
            entries = parse_listing(self._listing_html(folder_id))
            if len(entries) >= self.MAX_ENTRIES:
                self.truncated = True
            for fid, name, is_folder in entries:
                if is_folder:
                    walk(fid, depth + 1)
                elif _is_image(name):
                    refs.append(PhotoRef(fid, name))

        walk(self.folder_id, 0)
        if not refs:
            raise SourceError("لم أجد صوراً في هذا المجلد. تأكد أن الرابط رابط مجلد، "
                              "وأن المشاركة مفتوحة لـ«أي شخص لديه الرابط».")
        return refs

    # ---------- قراءة عبر جسر Apps Script ----------
    def _bridge(self, **params):
        import requests
        params["token"] = self._gas_token
        r = requests.get(self._gas_url, params=params, timeout=120,
                         headers={"User-Agent": UA})
        if r.status_code != 200:
            raise SourceError("تعذّر الوصول إلى جسر الدرايف (%s)" % r.status_code)
        try:
            data = r.json()
        except Exception:
            raise SourceError("ردّ جسر الدرايف غير مفهوم")
        if not data.get("ok"):
            raise SourceError("جسر الدرايف رفض الطلب: %s" % data.get("error"))
        return data

    def _list_bridge(self):
        data = self._bridge(action="list", folder=self.folder_id)
        refs = [PhotoRef(f["id"], f.get("name", f["id"]), int(f.get("size") or 0))
                for f in data.get("files", []) if _is_image(f.get("name", ""))]
        if not refs:
            raise SourceError("لم أجد صوراً في هذا المجلد. تأكد أن المجلد فيه صور، "
                              "وأن حسابك يملكه.")
        return refs

    def _download_bridge(self, file_id):
        import base64
        data = self._bridge(action="get", id=file_id)
        return base64.b64decode(data.get("data") or "")

    # ---------- قراءة بحساب الخدمة ----------
    def _list_authenticated(self):
        refs, seen = [], set()

        def walk(folder_id, depth):
            if depth > self.max_depth or folder_id in seen:
                return
            seen.add(folder_id)
            token = None
            while True:
                resp = self._svc.files().list(
                    q="'%s' in parents and trashed = false" % folder_id,
                    fields="nextPageToken, files(id,name,mimeType,size)",
                    pageSize=1000, pageToken=token,
                    includeItemsFromAllDrives=True, supportsAllDrives=True,
                ).execute()
                for f in resp.get("files", []):
                    if f.get("mimeType") == FOLDER_MIME:
                        walk(f["id"], depth + 1)
                    elif _is_image(f.get("name", "")):
                        refs.append(PhotoRef(f["id"], f.get("name", f["id"]),
                                             int(f.get("size") or 0)))
                token = resp.get("nextPageToken")
                if not token:
                    break

        walk(self.folder_id, 0)
        if not refs:
            raise SourceError("لم أجد صوراً في هذا المجلد. تأكد أن المجلد مشارَك مع "
                              "بريد حساب الخدمة بصلاحية «مشاهد».")
        return refs

    def _download_authenticated(self, file_id):
        from googleapiclient.http import MediaIoBaseDownload
        req = self._svc.files().get_media(fileId=file_id, supportsAllDrives=True)
        buf = io.BytesIO()
        dl = MediaIoBaseDownload(buf, req, chunksize=4 * 1024 * 1024)
        done = False
        while not done:
            _, done = dl.next_chunk()
        return buf.getvalue()

    # ---------- التنزيل ----------
    def open_for_index(self, source_id, max_side=1600):
        """نسخة مصغّرة (سريعة) تكفي لكشف الوجوه."""
        if self._gas_url:
            return self._download_bridge(source_id)
        if self._svc is not None:
            return self._download_authenticated(source_id)
        r = self._get(THUMB_URL % (source_id, max_side), timeout=90)
        if r.status_code != 200 or not r.content:
            # احتياط: الأصل
            return self.open(source_id)
        ctype = (r.headers.get("Content-Type") or "").lower()
        if not ctype.startswith("image/"):
            return self.open(source_id)
        return r.content

    def open(self, source_id):
        """الأصل الكامل للتحميل."""
        if self._gas_url:
            return self._download_bridge(source_id)
        if self._svc is not None:
            return self._download_authenticated(source_id)
        r = self._get(ORIGINAL_URL % source_id, timeout=180)
        ctype = (r.headers.get("Content-Type") or "").lower()
        if r.status_code == 200 and r.content and not ctype.startswith("text/html"):
            return r.content
        r2 = self._get(ORIGINAL_URL_2 % source_id, timeout=180)
        ctype2 = (r2.headers.get("Content-Type") or "").lower()
        if r2.status_code != 200 or not r2.content or ctype2.startswith("text/html"):
            raise SourceError("فشل تنزيل الصورة من درايف (%s)" % r2.status_code)
        return r2.content


def make_source(kind, ref, **kw):
    if kind == "drive":
        return DriveFolderSource(ref, **kw)
    if kind == "local":
        return LocalFolderSource(ref)
    raise SourceError("نوع مصدر غير معروف: %s" % kind)
