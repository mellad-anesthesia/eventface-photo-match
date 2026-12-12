# Event Photo Face Match

[العربية](README.ar.md) · English

**The problem:** a photographer shoots hundreds of photos at an event, and guests cannot find the ones they are in.

**The solution:** one permanent link and one permanent QR code. A guest scans the code, uploads a selfie, and gets back only the photos they appear in, ready to download.

**Milad M.Hussein**

## Quick start

Three steps, about fifteen minutes. Everything below assumes you already have the folder of event photos sitting in Google Drive.

**1. Run it.** You need Docker, or Python 3.10+ if you prefer to run it directly.

```bash
git clone https://github.com/mellad-anesthesia/eventface-photo-match.git
cd eventface-photo-match
docker build -t eventface .
docker run -d --name eventface -p 8080:8080 \
  -e ADMIN_PASSWORD='choose-a-strong-password' \
  -e SECRET_KEY="$(openssl rand -hex 32)" \
  -e PUBLIC_BASE_URL='https://photos.example.com' \
  -e GAS_URL='https://script.google.com/macros/s/XXXX/exec' \
  -e GAS_TOKEN='the-bridge-secret' \
  -v eventface-data:/data \
  eventface
```

`PUBLIC_BASE_URL` is the address printed on the QR code, so it has to be the real public address of your copy. The `-v` volume holds the face index; without it the index disappears on every restart.

**2. Connect your Drive folder.** The folder stays private, so the app needs a small Google Apps Script bridge to read it as you. Open [script.google.com](https://script.google.com), create a project, paste the contents of `bridge/Code.gs`, replace the placeholder `TOKEN` with a secret of your own (`openssl rand -hex 20`), then Deploy → New deployment → **Web app** with **Execute as: Me** and **Who has access: Anyone**. Copy the `/exec` URL into `GAS_URL` and your secret into `GAS_TOKEN`, then restart the container.

**3. Point it at the folder and print the QR.** Open `/admin`, enter `ADMIN_PASSWORD` (there is no username), paste the Drive folder link, save, and press **Index new**. Then open `/qr` and print the page. That is the code you hand to guests, and it never changes.

Detailed steps for each of these are below.

## How it works

```mermaid
flowchart LR
  D[("Private Google Drive folder<br/>event photos")]
  S["Your server<br/>Flask + OpenCV"]
  I[("Face index<br/>128 numbers per face")]
  G["Guest scans the QR<br/>and uploads a selfie"]

  D -- "Index button reads the folder<br/>through the Apps Script bridge" --> S
  S --> I
  G -- selfie --> S
  I -- "similarity above threshold<br/>only that guest's photos" --> G
  S -. "originals fetched from Drive<br/>when the guest downloads" .-> D
```

1. **The photographer** drops the event photos into one Drive folder and presses Index. The app reads the folder, finds every face, and stores a 128-number embedding per face. The photos themselves stay where they are.
2. **A guest** opens the permanent link or scans the printed QR and uploads a selfie.
3. **The app** compares the selfie to the index and returns only the photos whose faces match it above the threshold. The guest downloads one photo or all of them as a ZIP.
4. **Nothing else is stored.** The selfie is decoded in memory and never written to disk. Originals are pulled from Drive on demand and only small thumbnails are cached for speed.

The link and the QR are tied to the site, not to an event, so the same printed code works at every event. Between events you add photos to the same folder and press Index again.

## What a guest sees

- A single Arabic, right-to-left page with your name on it.
- One button: upload a selfie.
- Their photos only, each with a download button, plus a "download all" ZIP.
- Nothing about other guests, no gallery, no names.

## The operator's workflow

1. Upload the event photos to your one Drive folder. Do not share the folder with anyone.
2. Open `/admin`, press **Index new**. Only new images are processed. Progress shows on the same page.
3. Print `/qr` once. Keep the printed sheet for every event.
4. If a guest says a photo is missing, raise the sensitivity (lower the threshold, 0.35 is looser than 0.50) and try again, or check that the photo actually shows their face clearly.

## The Drive bridge

Google Drive folders that are not shared cannot be read by a stranger's server. The bridge is a tiny script that runs inside your own Google account and answers two questions for the app: "list the images in this folder" and "give me this image". It is protected by the secret you set in the script, and it refuses every request without it.

1. Open [script.google.com](https://script.google.com) and create a new project.
2. Copy all of `bridge/Code.gs` into the editor.
3. Replace `var TOKEN = "PUT-YOUR-LONG-RANDOM-SECRET-HERE";` with your own secret. Generate one with `openssl rand -hex 20`.
4. Deploy → **New deployment** → type **Web app**:
   - **Execute as:** **Me** (the account that owns the photos).
   - **Who has access:** **Anyone**. The URL has to be reachable by your server; the secret is what protects it.
5. Authorize when asked (Authorize access → your account → Advanced → Go to project → Allow).
6. Copy the **Web app URL** (it ends in `/exec`) into `GAS_URL`, and your secret into `GAS_TOKEN`.
7. Restart the app so it picks both up.

Check it from a terminal (fill in your own values):

```bash
curl -s "$GAS_URL?token=$GAS_TOKEN&action=list&folder=YOUR_FOLDER_ID"
# expect: {"ok":true,"files":[...]}
curl -s "$GAS_URL?token=wrong&action=list&folder=x"
# expect: {"ok":false,"error":"forbidden"}
```

If you would rather not use Apps Script, you can create a Google service account instead, set `GOOGLE_SERVICE_ACCOUNT_JSON` (or `GOOGLE_SERVICE_ACCOUNT_FILE`), and share the folder with the service account's email as a viewer. The bridge avoids the Google Cloud project and the key file, which is why it is the default here.

## Configuration

| Variable | Required | Purpose |
| --- | --- | --- |
| `ADMIN_PASSWORD` | yes | Password for `/admin`. If empty, a temporary one is generated and printed in the log. |
| `SECRET_KEY` | yes in production | Signs sessions and guest download links. Long and stable. Changing it invalidates links already handed out. |
| `PUBLIC_BASE_URL` | yes | The public address of your copy, used in the QR code. |
| `GAS_URL` / `GAS_TOKEN` | yes with the bridge | The Apps Script web app URL and its secret. |
| `DATA_DIR` | no, default `./data` | Where the index database and thumbnails live. |
| `MATCH_THRESHOLD` | no, default 0.40 | Starting match sensitivity. 0.35 looser, 0.50 stricter. Changeable in `/admin`. |
| `MATCH_PER_BROWSER`, `MATCH_PER_IP`, `LOGIN_PER_IP` | no | Attempt limits, 12 / 180 / 10 by default. |
| `SITE_NAME` | no | Default name shown to guests. |
| `GOOGLE_SERVICE_ACCOUNT_JSON` or `GOOGLE_SERVICE_ACCOUNT_FILE` | no | Service account instead of the bridge. |
| `HF_TOKEN` + `HF_INDEX_REPO` | no | Keep a copy of the index in a private Hugging Face dataset and restore it at boot. Useful on hosts with no persistent disk. |
| `SESSION_COOKIE_SECURE` | no, default 1 | Set to `0` only for plain HTTP testing on your own machine. |
| `PORT` | no, default 8000 | Port used by `python app.py`. |

## Running without Docker, and in production

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements-server.txt
python fetch_models.py        # downloads the SFace and YuNet ONNX models into models/
export ADMIN_PASSWORD='...' SECRET_KEY="$(openssl rand -hex 32)" PUBLIC_BASE_URL='https://...'
export GAS_URL='...' GAS_TOKEN='...' DATA_DIR="$PWD/data"
python app.py                 # port 8000
```

For production, run gunicorn with one worker. The face model is loaded once per process, and indexing runs in a thread inside it, so several workers would mean several model copies and competing index jobs.

```bash
gunicorn -w 1 -k gthread --threads 8 -t 300 -b 0.0.0.0:8080 app:app
```

Behind a proxy, make sure `PUBLIC_BASE_URL` matches the public address and that the proxy allows uploads of a few megabytes.

## Repository layout

```
app.py                  Flask routes: guest page, matching, downloads, ZIP, admin, QR
faceengine.py           YuNet detection, SFace embeddings, cosine comparison
sources.py              Drive reads: Apps Script bridge or service account
db.py                   SQLite: site, photos, faces, index jobs
persist.py              Optional index backup to Hugging Face
fetch_models.py         Downloads the ONNX models
bridge/Code.gs          Google Apps Script bridge
templates/, static/     Arabic RTL interface
Dockerfile              Ready-to-run image
.env.example            Template for every variable above
```

## Security notes

- The selfie is decoded in memory only and never written to disk.
- Guest photo links are signed and time limited. A tampered link returns 410.
- `/admin` is protected by a password session, and every form checks a CSRF token.
- The bridge refuses any request without the right secret, and the Drive folder stays private.
- Keep `SECRET_KEY`, `ADMIN_PASSWORD` and `GAS_TOKEN` in environment variables, never in code or in a repository.
- Uploads above 16 megapixels (4000×4000) are rejected before decoding, so a huge image cannot exhaust memory.

## Honest limits

- **About 3 seconds per photo download**, because each original comes through Apps Script. The ZIP download is the better path for a guest who wants everything.
- **No HEIC.** iPhone default photos have to be exported or converted first. Supported: JPG, PNG, WebP, BMP, TIFF.
- **Accuracy depends on the photos.** Clear, well lit, front facing, several photos per person. Profile shots, sunglasses, masks, or small distant faces will miss.
- **The free Render tier sleeps** after 15 minutes idle, so the first visit afterwards waits for the container to start (measured: 19.7 s cold, 0.2-0.6 s warm). The workflow in `.github/workflows/keep-alive.yml` pings the site every five minutes so it never goes cold. GitHub's scheduler is best-effort, so a rare gap is still possible; a paid always-on instance removes it entirely.
- **The index needs persistent storage.** On hosts without a disk, set `HF_TOKEN` and `HF_INDEX_REPO` or the index is lost on redeploy and has to be rebuilt.
- **Rate limits live in memory**: 12 matches per minute per browser, 180 per minute per IP, 10 login attempts. They reset on restart and apply per instance.
- **One worker only**, for the reason above.
- **Photos are not in this repository.** The index is SQLite and the images stay in Drive.

## Licence

MIT, copyright Milad M.Hussein. Chosen because it is the simplest permissive licence: anyone can use, change, or self-host this project as long as the copyright notice stays. No legal friction for a photographer who wants to share a tool.
