"""Face engine — `FaceMatcher` interface + 3 implementations + image decoding.

Engine choice (env FACE_ENGINE):
  - mock    : deterministic sha256-derived embeddings — zero ML, tests/dev ke liye.
              Same bytes -> same embedding (sim 1.0), alag bytes -> cosine ~0.
  - opencv  : PRIMARY — Haar cascade (opencv package ke saath bundled, offline)
              face detect karta hai, crop + resize + L2-normalised pixel-vector
              embed banata hai. Accuracy production-grade nahi hai isliye
              threshold env se tune hota hai (docs/face-attendance.md).
  - api     : external face service (FACE_API_URL/KEY env) — stdlib urllib, koi naya dep nahi.

PRIVACY: yahan kabhi raw photo store nahi hoti — sirf embedding vectors.
Logs mein base64/image kabhi nahi jata.
"""
import base64
import hashlib
import io
import math
from functools import lru_cache
from typing import Protocol, runtime_checkable

from app.core.config import settings

# ---------------------------------------------------------------- errors
class FaceEngineError(Exception):
    """Base — engine misconfig/service down."""


class ImageDecodeError(FaceEngineError):
    """Invalid base64 / non-image / too large."""


class NoFaceError(FaceEngineError):
    """Image mein koi face nahi mila."""


class MultipleFacesError(FaceEngineError):
    """Image mein ek se zyada faces."""


# ---------------------------------------------------------------- interface
@runtime_checkable
class FaceMatcher(Protocol):
    def embed(self, image_bytes: bytes) -> list[float]: ...

    def similarity(self, a: list[float], b: list[float]) -> float: ...

    def liveness_ok(self, image_bytes: bytes) -> bool: ...


def cosine_similarity(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0 or nb == 0:
        return 0.0
    return dot / (na * nb)


def _credible_face_boxes(faces) -> list[tuple[int, int, int, int]]:
    """Collapse overlapping Haar hits and discard tiny secondary artifacts.

    Haar cascades can return overlapping boxes for one tilted face, plus small
    background false positives. Keep a second, spatially distinct detection as
    a real additional face only when it is at least 40% of the largest face's
    area. Comparable-size separate faces still fail closed.
    """
    boxes = sorted(
        ((int(x), int(y), int(w), int(h)) for x, y, w, h in faces if w > 0 and h > 0),
        key=lambda box: box[2] * box[3],
        reverse=True,
    )
    distinct: list[tuple[int, int, int, int]] = []
    for box in boxes:
        x, y, w, h = box
        area = w * h
        overlaps_existing = False
        for ox, oy, ow, oh in distinct:
            intersection = max(0, min(x + w, ox + ow) - max(x, ox)) * max(
                0, min(y + h, oy + oh) - max(y, oy)
            )
            if intersection / min(area, ow * oh) >= 0.5:
                overlaps_existing = True
                break
        if not overlaps_existing:
            distinct.append(box)

    if len(distinct) < 2:
        return distinct
    largest_area = distinct[0][2] * distinct[0][3]
    return [box for box in distinct if box[2] * box[3] >= largest_area * 0.4]


# ---------------------------------------------------------------- mock engine
class MockFaceMatcher:
    """Deterministic, zero-ML. embed = sha256 se banaya fixed-dim vector.

    Test semantics: ek hi image -> sim 1.0 (match); alag image -> ~0 (mismatch).
    Face detection NAHI karta (dev/test only).
    """

    # Hash vectors are not pose-invariant identity embeddings.
    supports_enrollment_consistency = False
    _DIM = 128

    def embed(self, image_bytes: bytes) -> list[float]:
        digest = hashlib.sha256(image_bytes).digest()  # 32 bytes
        vals = [b / 255.0 - 0.5 for b in digest]
        # 32 -> 128 dims (deterministic tiling)
        vector = (vals * (self._DIM // len(vals) + 1))[: self._DIM]
        return vector

    def similarity(self, a: list[float], b: list[float]) -> float:
        return cosine_similarity(a, b)

    def liveness_ok(self, image_bytes: bytes) -> bool:
        return True  # mock mein hamesha pass


# ---------------------------------------------------------------- opencv engine
class OpenCvFaceMatcher:
    """Haar face detection plus a pose-sensitive pixel descriptor.

    The pixel vector is not a genuine identity embedding, so it must not be
    used to reject different enrollment poses as if they were different people.
    """

    supports_enrollment_consistency = False

    def __init__(self):
        try:
            import cv2
            import numpy as np
        except ImportError as exc:  # pragma: no cover
            raise FaceEngineError(
                "opencv-python-headless install nahi hai — `pip install -r "
                "requirements.txt` karein ya FACE_ENGINE=mock rakhein"
            ) from exc
        self._cv2 = cv2
        self._np = np
        cascade_path = cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
        self._detector = cv2.CascadeClassifier(cascade_path)
        if self._detector.empty():  # pragma: no cover
            raise FaceEngineError("Haar cascade load nahi hui")

    def _detect(self, image_bytes: bytes):
        arr = self._np.frombuffer(image_bytes, dtype=self._np.uint8)
        img = self._cv2.imdecode(arr, self._cv2.IMREAD_COLOR)
        if img is None:
            raise ImageDecodeError("Image decode nahi hui")
        gray = self._cv2.cvtColor(img, self._cv2.COLOR_BGR2GRAY)
        # A stronger grouping threshold and minimum face size reduce small Haar
        # cascade false positives in backgrounds while keeping a close selfie
        # face detectable. Do not silently pick one result when several remain.
        faces = self._detector.detectMultiScale(
            gray, scaleFactor=1.1, minNeighbors=8, minSize=(64, 64)
        )
        return img, _credible_face_boxes(faces)

    def embed(self, image_bytes: bytes) -> list[float]:
        img, faces = self._detect(image_bytes)
        if len(faces) == 0:
            raise NoFaceError("Chehra nahi mila")
        if len(faces) > 1:
            raise MultipleFacesError("Ek se zyada chehre mile")
        # sabse bada face crop karo
        x, y, w, h = max(faces, key=lambda f: f[2] * f[3])
        face = img[y : y + h, x : x + w]
        face = self._cv2.resize(face, (64, 64))
        gray = self._cv2.cvtColor(face, self._cv2.COLOR_BGR2GRAY).astype("float32")
        vec = gray.flatten()
        vec = vec - vec.mean()                      # mean-centre
        norm = float(self._np.linalg.norm(vec)) or 1.0
        return (vec / norm).tolist()

    def similarity(self, a: list[float], b: list[float]) -> float:
        return cosine_similarity(a, b)

    def liveness_ok(self, image_bytes: bytes) -> bool:
        try:
            _, faces = self._detect(image_bytes)
            return len(faces) == 1
        except FaceEngineError:
            return False


# ---------------------------------------------------------------- api engine
class ApiFaceMatcher:
    """External face API (FACE_ENGINE=api). POST {"image": base64} ->
    {"embedding": [floats]}. Stdlib urllib — koi naya dependency nahi."""

    supports_enrollment_consistency = True

    def _call(self, image_bytes: bytes) -> list[float]:
        if not settings.FACE_API_URL:
            raise FaceEngineError("FACE_API_URL set nahi hai (FACE_ENGINE=api)")
        import json
        import urllib.request

        payload = json.dumps(
            {"image": base64.b64encode(image_bytes).decode()}
        ).encode()
        req = urllib.request.Request(
            settings.FACE_API_URL,
            data=payload,
            headers={
                "Content-Type": "application/json",
                **(
                    {"Authorization": f"Bearer {settings.FACE_API_KEY}"}
                    if settings.FACE_API_KEY
                    else {}
                ),
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                data = json.loads(resp.read().decode())
        except Exception as exc:
            raise FaceEngineError(f"Face API call fail: {exc}") from exc
        embedding = data.get("embedding")
        if not isinstance(embedding, list) or not embedding:
            raise FaceEngineError("Face API se embedding nahi aayi")
        return [float(x) for x in embedding]

    def embed(self, image_bytes: bytes) -> list[float]:
        return self._call(image_bytes)

    def similarity(self, a: list[float], b: list[float]) -> float:
        return cosine_similarity(a, b)

    def liveness_ok(self, image_bytes: bytes) -> bool:
        # v1: API engine par liveness passthrough; zarurat par alae endpoint se
        return True


# ---------------------------------------------------------------- factory
@lru_cache(maxsize=1)
def get_face_matcher() -> FaceMatcher:
    engine = settings.FACE_ENGINE
    if engine == "mock":
        return MockFaceMatcher()
    if engine == "opencv":
        return OpenCvFaceMatcher()
    if engine == "api":
        return ApiFaceMatcher()
    raise FaceEngineError(f"Unknown FACE_ENGINE: {engine}")  # pragma: no cover


# ---------------------------------------------------------------- image decode
_MAGIC = (
    (b"\xff\xd8\xff", "jpeg"),
    (b"\x89PNG\r\n\x1a\n", "png"),
    (b"GIF8", "gif"),
    (b"BM", "bmp"),
    (b"RIFF", "webp"),  # + 'WEBP' aage check hota hai
)


def decode_image(data: str) -> bytes:
    """Defensive decode: data-URI ya raw base64 -> clean image bytes.

    - size limit (env FACE_MAX_IMAGE_BYTES, default 2MB)
    - magic-byte check (non-image reject)
    - Pillow se verify + DOBARA encode = EXIF strip (privacy rule)
    """
    raw_b64 = data
    if data.startswith("data:"):
        header, sep, b64 = data.partition(",")
        if not sep or ";base64" not in header:
            raise ImageDecodeError("Sirf base64 image accept hoti hai")
        raw_b64 = b64
    raw_b64 = "".join(raw_b64.split())  # whitespace/newlines hatao
    try:
        raw = base64.b64decode(raw_b64, validate=True)
    except Exception as exc:
        raise ImageDecodeError("Base64 image invalid hai") from exc

    if len(raw) > settings.FACE_MAX_IMAGE_BYTES:
        raise ImageDecodeError(
            f"Image bahut badi hai (max {settings.FACE_MAX_IMAGE_BYTES // (1024 * 1024)} MB)"
        )
    if not any(raw.startswith(sig) for sig, _ in _MAGIC):
        raise ImageDecodeError("File image nahi hai (jpeg/png/gif/bmp/webp hi chalega)")

    try:
        from PIL import Image, ImageOps

        with Image.open(io.BytesIO(raw)) as img:
            img.load()  # corrupt file yahin pakadti hai
            # Camera photos often rely on EXIF orientation. Apply it before
            # stripping metadata, otherwise portrait/tilted shots reach the
            # face detector sideways and create spurious detections.
            oriented = ImageOps.exif_transpose(img)
            buf = io.BytesIO()
            oriented.convert("RGB").save(buf, format="PNG")
            return buf.getvalue()  # re-encode = EXIF/metadata strip
    except ImageDecodeError:
        raise
    except Exception as exc:
        raise ImageDecodeError("Image read nahi hui") from exc
