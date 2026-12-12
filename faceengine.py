"""كشف الوجوه واستخراج البصمات: OpenCV YuNet (كشف) + SFace (بصمة 128 رقم).

بدون dlib وبدون إنترنت: ملفات الموديل موجودة في مجلد models.
"""
import io
import os
import threading

import cv2
import numpy as np
from PIL import Image

# سقف البكسل: صورة أكبر من هذا تُرفض قبل فكّها (حماية من صورة تُفجّر الذاكرة)
MAX_IMAGE_PIXELS = int(os.environ.get("MAX_IMAGE_PIXELS", str(4000 * 4000)))
Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS

HERE = os.path.dirname(os.path.abspath(__file__))
MODEL_DIR = os.environ.get("MODEL_DIR", os.path.join(HERE, "models"))
DET_MODEL = os.path.join(MODEL_DIR, "face_detection_yunet_2023mar.onnx")
REC_MODEL = os.path.join(MODEL_DIR, "face_recognition_sface_2021dec.onnx")
EMB_DIM = 128


class Face:
    """وجه واحد: صندوق + نقاط الملامح + درجة الكشف."""

    __slots__ = ("raw", "score", "box")

    def __init__(self, raw, score, box):
        self.raw = raw      # 15 رقم: x,y,w,h + 5 نقاط + الدرجة (بإحداثيات الصورة الأصلية)
        self.score = score
        self.box = box

    @property
    def area(self):
        return max(0.0, float(self.box[2])) * max(0.0, float(self.box[3]))


class FaceEngine:
    def __init__(self, det_max_side=1024, score_threshold=0.65):
        for p in (DET_MODEL, REC_MODEL):
            if not os.path.exists(p):
                raise FileNotFoundError("ملف الموديل غير موجود: %s" % p)
        self.det = cv2.FaceDetectorYN.create(DET_MODEL, "", (320, 320), score_threshold, 0.3, 5000)
        self.rec = cv2.FaceRecognizerSF.create(REC_MODEL, "")
        self.det_max_side = int(det_max_side)
        # كائنات OpenCV غير آمنة للاستخدام من أكثر من خيط في نفس الوقت
        self._lock = threading.Lock()

    def detect(self, bgr):
        """يرجع قائمة Face. يقلّص الصورة الكبيرة للكشف فقط، ثم يرجع الإحداثيات للأصل."""
        if bgr is None or bgr.size == 0:
            return []
        h0, w0 = bgr.shape[:2]
        scale = min(1.0, float(self.det_max_side) / float(max(h0, w0)))
        if scale < 1.0:
            img = cv2.resize(bgr, (max(1, int(round(w0 * scale))), max(1, int(round(h0 * scale)))),
                             interpolation=cv2.INTER_AREA)
        else:
            img = bgr
        h, w = img.shape[:2]
        with self._lock:
            self.det.setInputSize((w, h))
            _, rows = self.det.detect(img)
        out = []
        if rows is None:
            return out
        for row in rows:
            raw = row.astype(np.float32).copy()
            raw[:4] /= scale
            raw[4:14] /= scale
            out.append(Face(raw, float(row[14]), [float(v) for v in raw[:4]]))
        return out

    def embed(self, bgr, face):
        """بصمة الوحدة (L2-normalized) لوجه واحد."""
        with self._lock:
            aligned = self.rec.alignCrop(bgr, face.raw.reshape(1, -1))
            feat = self.rec.feature(aligned).flatten().astype(np.float32)
        n = float(np.linalg.norm(feat))
        if n > 0:
            feat = feat / n
        return feat


def image_size(data):
    """أبعاد الصورة من الترويسة فقط، بدون فكّها. يرجع (w,h) أو None."""
    try:
        with Image.open(io.BytesIO(data)) as im:
            return im.size
    except Exception:
        return None


# مقاييس الفكّ المخفَّضة داخل مفكّك JPEG نفسه (DCT scaling).
# بدونها تُفكّ صورة ٢٤ ميغابكسل كاملة = ٧٢ ميجا في الذاكرة دفعة واحدة.
_CV_REDUCED = (
    (1, cv2.IMREAD_COLOR),
    (2, cv2.IMREAD_REDUCED_COLOR_2),
    (4, cv2.IMREAD_REDUCED_COLOR_4),
    (8, cv2.IMREAD_REDUCED_COLOR_8),
)


def _decode_pil(data, limit):
    """احتياط لمن لا يقرأه OpenCV (HEIC مثلاً)."""
    try:
        with Image.open(io.BytesIO(data)) as im:
            try:
                im.draft("RGB", (2048, 2048))
            except Exception:
                pass
            w, h = im.size
            if w <= 0 or h <= 0:
                return None
            if w * h > limit:
                sc = (float(limit) / float(w * h)) ** 0.5
                im = im.resize((max(1, int(w * sc)), max(1, int(h * sc))), Image.BILINEAR)
            im = im.convert("RGB")
            return np.asarray(im)[:, :, ::-1].copy()
    except Exception:
        return None


def decode_image(data, max_pixels=None):
    """bytes -> BGR ndarray أو None. يختار مقياس الفكّ من الترويسة، فلا تُحمَّل صورة ضخمة كاملة."""
    if not data:
        return None
    size = image_size(data)
    if size is None:
        return None
    limit = MAX_IMAGE_PIXELS if max_pixels is None else int(max_pixels)
    w, h = size
    if w <= 0 or h <= 0:
        return None
    pixels = w * h
    if pixels > limit:
        target = limit * 2
        scale = 1
        for r, _flag in _CV_REDUCED[1:]:
            if pixels // (r * r) <= target:
                scale = r
                break
        else:
            scale = 8
    else:
        scale = 1
    arr = np.frombuffer(data, dtype=np.uint8)
    if arr.size == 0:
        return None
    img = cv2.imdecode(arr, dict(_CV_REDUCED)[scale])
    if img is None:
        return _decode_pil(data, limit)
    hh, ww = img.shape[:2]
    if hh * ww > limit:
        sc = (float(limit) / float(hh * ww)) ** 0.5
        img = cv2.resize(img, (max(1, int(ww * sc)), max(1, int(hh * sc))),
                         interpolation=cv2.INTER_AREA)
    return img


def cosine(query, matrix):
    """تشابه جيبي بين متجه واحد ومصفوفة (N, D) — كل الصفوف مطبَّعة."""
    if matrix is None or len(matrix) == 0:
        return np.zeros(0, dtype=np.float32)
    return np.asarray(matrix, dtype=np.float32) @ np.asarray(query, dtype=np.float32)
