"""حفظ الفهرس خارج الجهاز.

على استضافة بلا قرص دائم (مثل الخطة المجانية في Render) يُمسح كل ملف
مكتوب عند توقّف الخدمة أو إعادة نشرها. نرفع نسخة مضغوطة من قاعدة
البيانات والمصغّرات إلى مستودع Hugging Face خاص، ونعيدها عند الإقلاع،
فلا يحتاج الموقع إلى إعادة فهرسة بعد كل سكون.
"""
import os
import tarfile
import tempfile

ARCHIVE = "index.tar.gz"


def _token():
    return os.environ.get("HF_TOKEN", "").strip()


def _repo():
    return os.environ.get("HF_INDEX_REPO", "").strip()


def enabled():
    return bool(_token() and _repo())


def restore(data_dir):
    """ينزّل النسخة المحفوظة ويفكّها في مجلد البيانات. يعيد True عند النجاح."""
    if not enabled():
        return False
    try:
        from huggingface_hub import hf_hub_download
        path = hf_hub_download(repo_id=_repo(), filename=ARCHIVE,
                               repo_type="dataset", token=_token())
        with tarfile.open(path, "r:gz") as tf:
            try:
                tf.extractall(data_dir, filter="data")
            except TypeError:          # بايثون أقدم من 3.12
                tf.extractall(data_dir)
        return True
    except Exception as exc:
        print("[persist] لا توجد نسخة محفوظة أو تعذّر تنزيلها:", exc, flush=True)
        return False


def save(data_dir):
    """يرفع قاعدة البيانات والمصغّرات بعد فهرسة ناجحة. يعيد True عند النجاح."""
    if not enabled():
        return False
    try:
        from huggingface_hub import HfApi
        tmp = tempfile.mkdtemp()
        archive = os.path.join(tmp, ARCHIVE)
        with tarfile.open(archive, "w:gz") as tf:
            for name in sorted(os.listdir(data_dir)):
                full = os.path.join(data_dir, name)
                if name == "thumbs" or name.endswith(".sqlite3") or name.endswith(".db"):
                    tf.add(full, arcname=name)
        HfApi(token=_token()).upload_file(
            path_or_fileobj=archive,
            path_in_repo=ARCHIVE,
            repo_id=_repo(),
            repo_type="dataset",
        )
        return True
    except Exception as exc:
        print("[persist] تعذّر رفع النسخة:", exc, flush=True)
        return False
