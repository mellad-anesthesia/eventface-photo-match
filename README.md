<div dir="rtl">

# موقع صور المناسبة — مطابقة الوجوه

موقع واحد، رابط واحد، وباركود QR واحد. المصوّر يرفع صور المناسبة على مجلد Google Drive خاص، والضيوف يفتحون نفس الرابط، يرفعون سيلفي، ويشاهدون صورهم هم فقط.

**Milad M.Hussein**

---

## ما الذي يفعله

- **للمصوّر:** مجلد صور واحد على Google Drive، وضغطة «فهرسة» بعد كل مناسبة. الرابط والباركود لا يتغيّران أبداً.
- **للضيف:** يمسح الباركود، يرفع سيلفي، تظهر له صوره هو فقط، مع تحميل لكل صورة أو تحميل الكل كملف ZIP.
- **الخصوصية:** صور الضيوف لا تختلط. كل ضيف يرى الصور التي يظهر فيها وجهه فقط. السيلفي يُقرأ في الذاكرة ولا يُحفظ على قرص ولا في أي مستودع.

## كيف يعمل

1. المصوّر يرفع صور المناسبة على مجلد واحد في Google Drive. **المجلد يبقى خاصاً** ولا يُشارك مع أحد.
2. من لوحة التحكم يلصق رابط المجلد مرة واحدة ويضغط «فهرسة». البرنامج يقرأ الصور عبر جسر صغير (Apps Script) يعمل داخل حساب المصوّر، يكشف كل وجه، ويحفظ لكل وجه بصمة رقمية من 128 رقماً.
3. الضيف يفتح الرابط أو يمسح الباركود، يرفع سيلفي، فيُقارَن وجهه بالبصمات المحفوظة، وتُعرض له الصور التي يشبه فيها وجهه بما يتجاوز الحد المحدد (0.40 افتراضياً).

الصور الأصلية لا تُخزَّن في الموقع: تُقرأ من درايف عند الطلب، ويُحفظ فقط مصغّر صغير في `data/thumbs` لعرض سريع.

## التقنيات

- Python 3.10+ وFlask.
- OpenCV مع نموذج **SFace** لاستخراج بصمة الوجه (128 رقماً)، والمقارنة بجيب التمام (cosine similarity).
- SQLite للفهرس، ومصغّرات JPEG للعرض.
- واجهة عربية من اليمين إلى اليسار، بلا أي إطار عمل في الواجهة.
- جسر Google Apps Script لقراءة مجلد درايف الخاص.

## التشغيل الذاتي

### المتطلبات

- Python 3.10 أو أحدث، أو Docker.
- خادم صغير (1 غيغابايت ذاكرة تكفي)، ورابط ثابت.
- نماذج SFace: ينزّلها `fetch_models.py` تلقائياً عند البناء إن لم تكن موجودة.

### Docker

```bash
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

### يدوياً

```bash
pip install -r requirements-server.txt
export ADMIN_PASSWORD='...' SECRET_KEY='...' PUBLIC_BASE_URL='https://...'
python app.py
```

### الجسر مع درايف (خطوات لمرة واحدة)

1. افتح [script.google.com](https://script.google.com) وأنشئ مشروعاً جديداً.
2. الصق محتوى `bridge/Code.gs`، وغيّر `TOKEN` إلى نص عشوائي طويل (40 حرفاً مثلاً).
3. Deploy ← New deployment ← Web app: **Execute as: Me**، **Who has access: Anyone**، ثم اسمح بالصلاحيات.
4. انسخ رابط تطبيق الويب إلى `GAS_URL`، والمفتاح إلى `GAS_TOKEN`.
5. المجلد يبقى خاصاً: لا تشاركه مع أحد. السكربت يقرأه بحسابك.

## متغيرات البيئة

انظر `.env.example`. الأهم: `ADMIN_PASSWORD`, `SECRET_KEY`, `PUBLIC_BASE_URL`, `GAS_URL`, `GAS_TOKEN`, واختيارياً `HF_TOKEN` و`HF_INDEX_REPO` لحفظ الفهرس في مستودع Hugging Face خاص حتى لا يُفقد بعد إعادة التشغيل.

## الحدود والحقائق الصريحة

- **كل صورة تاخذ نحو ٣ ثوانٍ** عند التحميل لأنها تمر عبر جسر Apps Script. للحفلات الكبيرة، «تحميل الكل» أنسب للضيف من تحميل صورة صورة.
- **الخطة المجانية في Render تُنيم الخدمة** بعد ١٥ دقيقة سكون؛ أول زيارة بعدها تاخذ نحو **١٨ ثانية** قبل أن ترد.
- **HEIC غير مدعوم** (صيغ iPhone الافتراضية). المدعوم: JPG، PNG، WebP، BMP، TIFF. الضيف يحتاج تصدير الصورة أو تحويلها.
- **دقة المطابقة تعتمد على الصور**: صور واضحة، إضاءة جيدة، وأكثر من صورة للشخص الواحد. الحد 0.40 يمكن رفعه أو خفضه من لوحة التحكم.
- **حدود المحاولات في الذاكرة**: ١٢ محاولة في الدقيقة لكل متصفح، و١٨٠ في الدقيقة لكل عنوان IP، و١٠ محاولات دخول. تُصفَّر عند إعادة التشغيل، وهي على نسخة واحدة.
- **الحجم الأقصى للصورة ١٦ ميغابكسل** (4000×4000)، ويُرفض ما فوقه قبل فكّ الترميز.
- **ملفات الصور نفسها لا تدخل المستودع**: الفهرس في SQLite، والصور تبقى في درايف.

## الترخيص

**MIT** — اخترته لأنه الأبسط: أي أحد يقدر يستخدم المشروع أو يعدّله أو يبنيه لمنصته، بشرط ذكر حقوق النشر. مناسب لأداة مصوّر يريد مشاركتها دون تعقيد قانوني.

</div>

---

# Event Photo Face Match

One site, one permanent link, one permanent QR code. The photographer drops event photos into a **private** Google Drive folder; guests open the same link, upload a selfie, and see only the photos they appear in.

**Milad M.Hussein**

## What it does

- **For the photographer:** one Drive folder and a single "Index" click after each event. The link and QR never change.
- **For the guest:** scan the QR, upload a selfie, get your own photos back, download one or all of them as a ZIP.
- **Privacy:** guests never see each other's photos, and the selfie is decoded in memory only — it is never written to disk or to any dataset.

## How it works

1. Photos go into one Drive folder that stays **private** and is never shared.
2. The admin pastes the folder link once and presses "Index". The app reads the folder through a small Google Apps Script bridge that runs inside the photographer's own account, detects every face, and stores a 128-number embedding per face.
3. A guest opens the link, uploads a selfie, and the app compares embeddings by cosine similarity, returning photos above the threshold (0.40 by default).

Originals are never stored on the server: they are fetched from Drive on demand, and only a small thumbnail is kept in `data/thumbs`.

## Stack

- Python 3.10+ with Flask.
- OpenCV **SFace** embeddings, cosine similarity.
- SQLite index, JPEG thumbnails.
- Arabic RTL interface, no front-end framework.
- A Google Apps Script bridge for private Drive access.

## Self-hosting

```bash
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

Bridge setup (once): create a project at [script.google.com](https://script.google.com), paste `bridge/Code.gs`, replace `TOKEN` with a long random secret, then Deploy → New deployment → Web app with **Execute as: Me** and **Who has access: Anyone**. Put the web app URL in `GAS_URL` and the secret in `GAS_TOKEN`. Keep the Drive folder private; the script reads it as you.

## Honest limits

- Each photo download takes about **3 seconds** because it goes through Apps Script. For big events the ZIP is the better path for guests.
- On Render's free tier the service sleeps after 15 minutes idle; the first visit afterwards waits about **18 seconds**.
- **HEIC is not supported** (the iPhone default). Supported: JPG, PNG, WebP, BMP, TIFF.
- Matching accuracy depends on the photos: clear shots, good light, and several photos per person. The threshold is adjustable from 0.40.
- Rate limits live in process memory: 12 matches/minute per browser, 180/minute per IP, 10 login attempts. They reset on restart and apply per instance.
- Uploads above 16 megapixels (4000×4000) are rejected before decoding.
- Photos are not in this repo: the index is SQLite and the images stay in Drive.

## Licence

**MIT.** Chosen because it is the simplest: anyone can use, change and build on this project as long as the copyright notice stays. Right for a photographer sharing a tool without legal friction.
