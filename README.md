<div dir="rtl">

# موقع صور المناسبة — مطابقة الوجوه

موقع واحد، رابط واحد، وباركود QR واحد. المصوّر يرفع صور المناسبة على مجلد Google Drive **خاص**، والضيوف يفتحون نفس الرابط، يرفعون سيلفي، ويشاهدون صورهم هم فقط.

**Milad M.Hussein**

---

## ما الذي يفعله

- **للمصوّر:** مجلد صور واحد على Google Drive، وضغطة «فهرسة» بعد كل مناسبة. الرابط والباركود لا يتغيّران أبداً، فتُطبع مرة واحدة.
- **للضيف:** يمسح الباركود، يرفع سيلفي، تظهر له صوره هو فقط، مع تحميل لكل صورة أو تحميل الكل كملف ZIP.
- **الخصوصية:** كل ضيف يرى الصور التي يظهر فيها وجهه فقط. السيلفي يُقرأ في الذاكرة ولا يُحفظ على قرص ولا في أي مستودع. الصور الأصلية تبقى في درايف ولا تُنسخ إلى الخادم.

## كيف يعمل

1. المصوّر يرفع صور المناسبة على مجلد واحد في Google Drive. **المجلد يبقى خاصاً** ولا يُشارك مع أحد.
2. من لوحة التحكم يلصق رابط المجلد مرة واحدة ويضغط «فهرسة». البرنامج يقرأ الصور عبر جسر صغير (Google Apps Script) يعمل داخل حساب المصوّر، يكشف كل وجه، ويحفظ لكل وجه بصمة رقمية من 128 رقماً.
3. الضيف يفتح الرابط أو يمسح الباركود، يرفع سيلفي، فيُقارَن وجهه بالبصمات المحفوظة، وتُعرض له الصور التي يشبه فيها وجهه بما يتجاوز الحد المحدد (0.40 افتراضياً).

الصور الأصلية لا تُخزَّن في الموقع: تُقرأ من درايف عند الطلب، ويُحفظ فقط مصغّر صغير في `data/thumbs` لعرض سريع.

## التقنيات

- Python 3.10+ وFlask.
- OpenCV مع نموذج **SFace** لاستخراج بصمة الوجه (128 رقماً)، والمقارنة بجيب التمام (cosine similarity)، وكشف الوجوه بنموذج **YuNet**.
- SQLite للفهرس، ومصغّرات JPEG للعرض.
- واجهة عربية من اليمين إلى اليسار، بلا أي إطار عمل في الواجهة.
- جسر Google Apps Script لقراءة مجلد درايف الخاص، أو حساب خدمة Google اختيارياً.

## التشغيل الذاتي — خطوة بخطوة

### 1) المتطلبات

- Python 3.10 أو أحدث، أو Docker.
- خادم صغير (1 غيغابايت ذاكرة تكفي)، ورابط ثابت (نطاق أو عنوان الخدمة).
- إنترنت مرة واحدة عند البناء لتنزيل نماذج SFace وYuNet (سكربت `fetch_models.py`).

### 2) تشغيل بـ Docker

```bash
git clone https://github.com/mellad-anesthesia/eventface-photo-match.git
cd eventface-photo-match
docker build -t eventface .
docker run -d --name eventface -p 8080:8080 \
  -e ADMIN_PASSWORD='كلمة-سر-قوية' \
  -e SECRET_KEY="$(openssl rand -hex 32)" \
  -e PUBLIC_BASE_URL='https://photos.example.com' \
  -e GAS_URL='https://script.google.com/macros/s/XXXX/exec' \
  -e GAS_TOKEN='المفتاح-السري' \
  -v eventface-data:/data \
  eventface
```

- المجلد `-v eventface-data:/data` ضروري: فيه قاعدة الفهرس والمصغّرات. بدونه تفقد الفهرسة عند كل إعادة تشغيل.
- `PUBLIC_BASE_URL` هو الرابط الذي يُطبع في الباركود. بدونه يُستخدم عنوان الطلب الحالي، وقد يظهر رابط خاطئ خلف وسيط عكسي.

### 3) تشغيل يدوياً بلا Docker

```bash
git clone https://github.com/mellad-anesthesia/eventface-photo-match.git
cd eventface-photo-match
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements-server.txt
python fetch_models.py          # ينزّل نماذج SFace وYuNet إلى models/
export ADMIN_PASSWORD='كلمة-سر-قوية'
export SECRET_KEY="$(openssl rand -hex 32)"
export PUBLIC_BASE_URL='https://photos.example.com'
export GAS_URL='...' GAS_TOKEN='...'
export DATA_DIR="$PWD/data"
python app.py                   # يعمل على المنفذ 8000، أو ما تضبطه في PORT
```

في الإنتاج استخدم gunicorn بعامل واحد (الموديل يُحمَّل مرة واحدة في العملية):

```bash
gunicorn -w 1 -k gthread --threads 8 -t 300 -b 0.0.0.0:8080 app:app
```

### 4) الجسر مع درايف (خطوات لمرة واحدة)

الهدف: أن يقرأ الموقع مجلداً **خاصاً** دون أن تشاركه مع أحد ودون حساب خدمة مدفوع.

1. افتح [script.google.com](https://script.google.com) وأنشئ مشروعاً جديداً (New project).
2. افتح ملف `bridge/Code.gs` من هذا المستودع، وانسخ محتواه كاملاً إلى المحرّر.
3. غيّر السطر `var TOKEN = "PUT-YOUR-LONG-RANDOM-SECRET-HERE";` إلى مفتاح سري طويل خاص بك. أنشئه بأمر:
   ```bash
   openssl rand -hex 20
   ```
4. Deploy ← **New deployment** ← اختر النوع **Web app**، ثم:
   - **Description:** أي وصف.
   - **Execute as:** **Me** (حسابك أنت، صاحب مجلد الصور).
   - **Who has access:** **Anyone**. (هذا مطلوب كي يستطيع الخادم نداء الرابط. الحماية تأتي من المفتاح السري: كل طلب بلا مفتاح صحيح يُرَدّ بـ `forbidden`.)
5. اضغط Deploy، وامنح الصلاحيات لحسابك عند الطلب (Authorize access ← اختر حسابك ← Advanced ← Go to project ← Allow).
6. انسخ **Web app URL** (ينتهي بـ `/exec`). ضعه في `GAS_URL`، والمفتاح الذي كتبته في الخطوة 3 ضعه في `GAS_TOKEN`.
7. أعد تشغيل الخدمة بعد ضبط المتغيّرين.
8. **لا تشارك مجلد درايف مع أحد.** السكربت يقرأه بصلاحية حسابك أنت.

اختبار سريع أن الجسر يعمل (استبدل القيمتين):

```bash
curl -s "$GAS_URL?token=$GAS_TOKEN&action=list&folder=ضع-معرف-المجلد-هنا"
# يجب أن يعيد: {"ok":true,"files":[...]}
curl -s "$GAS_URL?token=wrong&action=list&folder=x"
# يجب أن يعيد: {"ok":false,"error":"forbidden"}
```

**بديل اختياري (حساب خدمة):** بدل الجسر يمكن ضبط `GOOGLE_SERVICE_ACCOUNT_JSON` (أو `GOOGLE_SERVICE_ACCOUNT_FILE`)، بشرط مشاركة مجلد درايف مع بريد حساب الخدمة بصلاحية «مشاهد». الجسر أبسط لأنه لا يحتاج مشروع Google Cloud ولا مفتاح حساب خدمة.

### 5) ربط المجلد وطباعة الباركود

1. افتح `https://موقعك/admin` وأدخل كلمة السر (`ADMIN_PASSWORD`). لا يوجد اسم مستخدم.
2. في «مجلد الصور» الصق رابط مجلد درايف كاملاً (مثل `https://drive.google.com/drive/folders/...`) أو معرّف المجلد وحده، واختر «اسم يظهر للضيوف»، ثم «حفظ المجلد». الحفظ يتحقق فوراً أن المجلد مقروء وفيه صور.
3. اضغط **«فهرسة الجديد»** وانتظر انتهاء المهمة (شريط الحالة في نفس الصفحة). الفهرسة تعالج الصور الجديدة فقط؛ «إعادة فهرسة الكل» تعيد معالجة كل شيء.
4. افتح `https://موقعك/qr` واطبع الصفحة. الباركود يشير إلى رابط الموقع الثابت. `/qr.png` يعطي صورة الباركود وحدها.
5. بعد كل مناسبة: ارفع الصور إلى نفس المجلد، ثم اضغط «فهرسة الجديد». لا حاجة لتغيير الرابط أو إعادة طباعة الباركود.

## متغيرات البيئة

| المتغيّر | إلزامي | الوظيفة |
| --- | --- | --- |
| `ADMIN_PASSWORD` | نعم | كلمة سر لوحة التحكم. إن تُركت فارغة تُولَّد كلمة مؤقتة تُطبع في السجل. |
| `SECRET_KEY` | نعم في الإنتاج | توقيع الجلسات وروابط تحميل الضيف. ثابت وطويل. تغييره يُبطل الروابط القائمة. |
| `PUBLIC_BASE_URL` | نعم | الرابط العام، يُستخدم في الباركود. |
| `GAS_URL` / `GAS_TOKEN` | نعم مع الجسر | عنوان تطبيق Apps Script والمفتاح السري. |
| `DATA_DIR` | لا (افتراضي `./data`) | مكان قاعدة الفهرس والمصغّرات. |
| `MATCH_THRESHOLD` | لا (0.40) | حساسية المطابقة الأولية. 0.35 أوسع، 0.50 أدق. قابلة للتغيير من اللوحة. |
| `MATCH_PER_BROWSER`, `MATCH_PER_IP`, `LOGIN_PER_IP` | لا | حدود المحاولات (12 / 180 / 10 افتراضياً). |
| `SITE_NAME` | لا | الاسم الافتراضي الظاهر للضيوف. |
| `GOOGLE_SERVICE_ACCOUNT_JSON` أو `GOOGLE_SERVICE_ACCOUNT_FILE` | لا | بديل الجسر لقراءة درايف. |
| `HF_TOKEN` + `HF_INDEX_REPO` | لا | حفظ الفهرس في مستودع Hugging Face خاص واستعادته عند الإقلاع (مفيد على استضافة بلا قرص دائم). |
| `SESSION_COOKIE_SECURE` | لا (1) | اجعله `0` فقط للتجربة على HTTP محلي. |
| `PORT` | لا (8000) | منفذ `python app.py`. |

## بنية المستودع

```
app.py                  مسارات Flask: صفحة الضيف، المطابقة، التحميل، ZIP، اللوحة، الباركود
faceengine.py           كشف الوجوه (YuNet) والبصمات (SFace) والمقارنة
sources.py              قراءة مجلد درايف: جسر Apps Script أو حساب خدمة
db.py                   SQLite: الموقع، الصور، الوجوه، مهام الفهرسة
persist.py              نسخ الفهرس احتياطياً إلى Hugging Face (اختياري)
fetch_models.py         تنزيل نماذج ONNX
bridge/Code.gs          كود جسر Google Apps Script
templates/, static/     الواجهة العربية RTL
Dockerfile              صورة جاهزة للتشغيل
.env.example            نموذج المتغيّرات
```

## الحدود والحقائق الصريحة

- **كل صورة تاخذ نحو ٣ ثوانٍ** عند التحميل لأنها تمر عبر جسر Apps Script. للحفلات الكبيرة، «تحميل الكل» (ZIP) أنسب للضيف من تحميل صورة صورة.
- **الخطة المجانية في Render تُنيم الخدمة** بعد ١٥ دقيقة سكون؛ أول زيارة بعدها تاخذ نحو **١٨ ثانية** قبل أن ترد.
- **HEIC غير مدعوم** (صيغ iPhone الافتراضية). المدعوم: JPG، PNG، WebP، BMP، TIFF. الضيف يحتاج تصدير الصورة أو تحويلها.
- **دقة المطابقة تعتمد على الصور**: صور واضحة، إضاءة جيدة، وأكثر من صورة للشخص الواحد. الحد 0.40 يمكن رفعه أو خفضه من لوحة التحكم. الوجوه الجانبية أو المغطاة أو البعيدة تفشل.
- **حدود المحاولات في الذاكرة**: ١٢ محاولة في الدقيقة لكل متصفح، و١٨٠ في الدقيقة لكل عنوان IP، و١٠ محاولات دخول. تُصفَّر عند إعادة التشغيل، وهي على نسخة واحدة.
- **الحجم الأقصى للصورة ١٦ ميغابكسل** (4000×4000)، ويُرفض ما فوقه قبل فكّ الترميز.
- **الفهرسة تعمل في خيط داخل العملية**، لذا شغّل عاملاً واحداً (worker) فقط: عدة عمّال تعني عدة نماذج في الذاكرة ومهام فهرسة متضاربة.
- **بلا قرص دائم** (مثل خطة Render المجانية) يُفقد الفهرس عند كل إعادة نشر إلا إذا ضبطت `HF_TOKEN` و`HF_INDEX_REPO`، أو استخدمت قرصاً/مجلداً دائماً.
- **ملفات الصور نفسها لا تدخل المستودع**: الفهرس في SQLite، والصور تبقى في درايف.

## ملاحظات أمنية

- السيلفي يُقرأ في الذاكرة فقط ولا يُكتب على قرص.
- روابط صور الضيف موقّعة بـ HMAC وتنتهي صلاحيتها؛ تعديل الرابط يعيد 410.
- اللوحة محمية بكلمة سر وجلسة، والنماذج تتحقق من رمز CSRF.
- الجسر يرفض أي طلب بلا المفتاح الصحيح، والمجلد يبقى خاصاً.
- ضع `SECRET_KEY` و`ADMIN_PASSWORD` و`GAS_TOKEN` في متغيّرات البيئة، لا في الكود ولا في المستودع.

## الترخيص

**MIT** — اخترته لأنه الأبسط: أي أحد يقدر يستخدم المشروع أو يعدّله أو يبنيه لمنصته، بشرط ذكر حقوق النشر. مناسب لأداة مصوّر يريد مشاركتها دون تعقيد قانوني.

</div>

---

# Event Photo Face Match

One site, one permanent link, one permanent QR code. The photographer drops event photos into a **private** Google Drive folder; guests open the same link, upload a selfie, and see only the photos they appear in.

**Milad M.Hussein**

## What it does

- **For the photographer:** one Drive folder and a single "Index" click after each event. The link and QR never change, so you print them once.
- **For the guest:** scan the QR, upload a selfie, get your own photos back, download one or all of them as a ZIP.
- **Privacy:** guests never see each other's photos, and the selfie is decoded in memory only — it is never written to disk or to any dataset. Originals stay in Drive and are never copied onto the server.

## How it works

1. Photos go into one Drive folder that stays **private** and is never shared.
2. The admin pastes the folder link once and presses "Index". The app reads the folder through a small Google Apps Script bridge that runs inside the photographer's own account, detects every face, and stores a 128-number embedding per face.
3. A guest opens the link, uploads a selfie, and the app compares embeddings by cosine similarity, returning photos above the threshold (0.40 by default).

Originals are never stored on the server: they are fetched from Drive on demand, and only a small thumbnail is kept in `data/thumbs`.

## Stack

- Python 3.10+ with Flask.
- OpenCV **SFace** embeddings with cosine similarity; **YuNet** for face detection.
- SQLite index, JPEG thumbnails.
- Arabic RTL interface, no front-end framework.
- A Google Apps Script bridge for private Drive access, or an optional Google service account.

## Self-hosting, step by step

### 1) Requirements

- Python 3.10+ or Docker.
- A small host (1 GB of RAM is enough) with a stable public URL.
- Internet once at build time so `fetch_models.py` can download the SFace and YuNet ONNX models.

### 2) Run with Docker

```bash
git clone https://github.com/mellad-anesthesia/eventface-photo-match.git
cd eventface-photo-match
docker build -t eventface .
docker run -d --name eventface -p 8080:8080 \
  -e ADMIN_PASSWORD='a-strong-password' \
  -e SECRET_KEY="$(openssl rand -hex 32)" \
  -e PUBLIC_BASE_URL='https://photos.example.com' \
  -e GAS_URL='https://script.google.com/macros/s/XXXX/exec' \
  -e GAS_TOKEN='the-bridge-secret' \
  -v eventface-data:/data \
  eventface
```

- The `-v eventface-data:/data` volume matters: it holds the index database and thumbnails. Without it you lose the index on every restart.
- `PUBLIC_BASE_URL` is the link printed on the QR. Without it the app falls back to the current request host, which can be wrong behind a proxy.

### 3) Run locally without Docker

```bash
git clone https://github.com/mellad-anesthesia/eventface-photo-match.git
cd eventface-photo-match
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements-server.txt
python fetch_models.py          # downloads SFace + YuNet into models/
export ADMIN_PASSWORD='a-strong-password'
export SECRET_KEY="$(openssl rand -hex 32)"
export PUBLIC_BASE_URL='https://photos.example.com'
export GAS_URL='...' GAS_TOKEN='...'
export DATA_DIR="$PWD/data"
python app.py                   # listens on 8000, or on PORT
```

In production run gunicorn with a single worker (the model loads once per process):

```bash
gunicorn -w 1 -k gthread --threads 8 -t 300 -b 0.0.0.0:8080 app:app
```

### 4) Set up the Drive bridge (once)

The goal: read a **private** Drive folder without sharing it with anyone and without a paid service account.

1. Open [script.google.com](https://script.google.com) and create a new project.
2. Copy the whole of `bridge/Code.gs` from this repo into the editor.
3. Replace `var TOKEN = "PUT-YOUR-LONG-RANDOM-SECRET-HERE";` with your own long random secret:
   ```bash
   openssl rand -hex 20
   ```
4. Deploy → **New deployment** → type **Web app**, then:
   - **Execute as:** **Me** (your account, the one that owns the photo folder).
   - **Who has access:** **Anyone**. This is required so the server can call the URL; the secret is what protects it, and any request without the right token is answered `forbidden`.
5. Deploy and authorize when asked (Authorize access → your account → Advanced → Go to project → Allow).
6. Copy the **Web app URL** (ends in `/exec`) into `GAS_URL`, and the secret from step 3 into `GAS_TOKEN`.
7. Restart the service so it picks up both variables.
8. **Do not share the Drive folder with anyone.** The script reads it with your own account.

Quick check that the bridge works (fill in your values):

```bash
curl -s "$GAS_URL?token=$GAS_TOKEN&action=list&folder=YOUR_FOLDER_ID"
# expect: {"ok":true,"files":[...]}
curl -s "$GAS_URL?token=wrong&action=list&folder=x"
# expect: {"ok":false,"error":"forbidden"}
```

**Optional alternative:** instead of the bridge you can set `GOOGLE_SERVICE_ACCOUNT_JSON` (or `GOOGLE_SERVICE_ACCOUNT_FILE`) and share the Drive folder with the service account email as a viewer. The bridge is simpler: no Google Cloud project and no service-account key.

### 5) Point it at a folder and print the QR

1. Open `https://your-site/admin` and enter the password (`ADMIN_PASSWORD`). There is no username.
2. Under "Photo folder" paste the full Drive folder link (e.g. `https://drive.google.com/drive/folders/...`) or the bare folder id, set the name guests see, and press save. Saving verifies the folder is readable and contains images.
3. Press **"Index new"** and wait for the job to finish (progress shows on the same page). Indexing only processes new images; "Re-index all" reprocesses everything.
4. Open `https://your-site/qr` and print the page. The QR points at the permanent site link. `/qr.png` returns the bare QR image.
5. After each event: upload the photos to the same folder and press "Index new". No link change, no reprint.

## Environment variables

| Variable | Required | Purpose |
| --- | --- | --- |
| `ADMIN_PASSWORD` | yes | Admin password. If empty, a temporary one is generated and printed to the log. |
| `SECRET_KEY` | yes in production | Signs sessions and guest download links. Long and stable; changing it invalidates existing links. |
| `PUBLIC_BASE_URL` | yes | Public URL used in the QR code. |
| `GAS_URL` / `GAS_TOKEN` | yes with the bridge | Apps Script web app URL and its secret. |
| `DATA_DIR` | no (`./data`) | Where the index database and thumbnails live. |
| `MATCH_THRESHOLD` | no (0.40) | Initial match sensitivity. 0.35 is looser, 0.50 is stricter. Adjustable in the admin page. |
| `MATCH_PER_BROWSER`, `MATCH_PER_IP`, `LOGIN_PER_IP` | no | Rate limits (12 / 180 / 10 by default). |
| `SITE_NAME` | no | Default name shown to guests. |
| `GOOGLE_SERVICE_ACCOUNT_JSON` or `GOOGLE_SERVICE_ACCOUNT_FILE` | no | Service-account alternative to the bridge. |
| `HF_TOKEN` + `HF_INDEX_REPO` | no | Back the index up to a private Hugging Face dataset and restore it at boot. Useful on hosts with no persistent disk. |
| `SESSION_COOKIE_SECURE` | no (1) | Set to `0` only for local HTTP testing. |
| `PORT` | no (8000) | Port for `python app.py`. |

## Repository layout

```
app.py                  Flask routes: guest page, matching, download, ZIP, admin, QR
faceengine.py           YuNet detection, SFace embeddings, cosine comparison
sources.py              Drive folder reads: Apps Script bridge or service account
db.py                   SQLite: site, photos, faces, index jobs
persist.py              Optional index backup to Hugging Face
fetch_models.py         Downloads the ONNX models
bridge/Code.gs          Google Apps Script bridge
templates/, static/     Arabic RTL interface
Dockerfile              Ready-to-run image
.env.example            Template for the variables above
```

## Honest limits

- Each photo download takes about **3 seconds** because it goes through Apps Script. For big events the ZIP download is the better path for guests.
- On Render's free tier the service sleeps after 15 minutes idle; the first visit afterwards waits about **18 seconds**.
- **HEIC is not supported** (the iPhone default). Supported: JPG, PNG, WebP, BMP, TIFF. Guests must export or convert.
- Matching accuracy depends on the photos: clear shots, good light, and several photos per person. The threshold is adjustable from 0.40. Profile, covered, or distant faces fail.
- Rate limits live in process memory: 12 matches/minute per browser, 180/minute per IP, 10 login attempts. They reset on restart and apply per instance.
- Uploads above 16 megapixels (4000×4000) are rejected before decoding.
- Indexing runs in a thread inside the process, so run a single worker: several workers mean several model copies in memory and competing index jobs.
- Without a persistent disk (Render free tier, for example) the index is lost on every redeploy unless `HF_TOKEN` and `HF_INDEX_REPO` are set or you mount a volume.
- Photos are not in this repo: the index is SQLite and the images stay in Drive.

## Security notes

- The selfie is decoded in memory only and never written to disk.
- Guest photo links are HMAC-signed and expire; a tampered link returns 410.
- The admin page is protected by a password session, and forms check a CSRF token.
- The bridge rejects any request without the right secret, and the Drive folder stays private.
- Keep `SECRET_KEY`, `ADMIN_PASSWORD` and `GAS_TOKEN` in environment variables, never in code or in the repo.

## Licence

**MIT.** Chosen because it is the simplest: anyone can use, change and build on this project as long as the copyright notice stays. Right for a photographer sharing a tool without legal friction.
