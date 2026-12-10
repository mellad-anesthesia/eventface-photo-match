"""تنزيل ملفات الموديل إن لم تكن موجودة (يحتاج إنترنت مرة واحدة عند التجهيز).

python fetch_models.py
"""
import os
import sys
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
MODELS = os.path.join(HERE, "models")
BASE = "https://github.com/opencv/opencv_zoo/raw/main/models/"
FILES = [
    ("face_detection_yunet/face_detection_yunet_2023mar.onnx", "face_detection_yunet_2023mar.onnx"),
    ("face_recognition_sface/face_recognition_sface_2021dec.onnx",
     "face_recognition_sface_2021dec.onnx"),
]


def main():
    os.makedirs(MODELS, exist_ok=True)
    for remote, local in FILES:
        path = os.path.join(MODELS, local)
        if os.path.exists(path) and os.path.getsize(path) > 100000:
            print("موجود:", local)
            continue
        print("تنزيل:", local)
        req = urllib.request.Request(BASE + remote, headers={"User-Agent": "eventface-setup/1.0"})
        with urllib.request.urlopen(req, timeout=180) as r:
            data = r.read()
        if len(data) < 100000:
            print("فشل: الملف صغير جداً", file=sys.stderr)
            return 1
        with open(path, "wb") as fh:
            fh.write(data)
        print("تم:", local, len(data), "بايت")
    return 0


if __name__ == "__main__":
    sys.exit(main())
