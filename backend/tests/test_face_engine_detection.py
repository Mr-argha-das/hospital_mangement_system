"""Regression tests for camera orientation and Haar false-positive filtering."""
import base64
import io

from PIL import Image

from app.services.face_engine import _credible_face_boxes, decode_image


def test_haar_small_secondary_candidate_is_ignored():
    # A large, centered selfie face plus a tiny background false detection.
    boxes = _credible_face_boxes([(100, 80, 200, 200), (420, 30, 72, 72)])
    assert boxes == [(100, 80, 200, 200)]


def test_haar_comparable_distinct_faces_are_still_rejected():
    boxes = _credible_face_boxes([(100, 80, 200, 200), (330, 90, 170, 170)])
    assert len(boxes) == 2


def test_overlapping_haar_hits_for_one_face_are_collapsed():
    boxes = _credible_face_boxes([(100, 80, 200, 200), (112, 92, 180, 180)])
    assert len(boxes) == 1


def test_decode_image_applies_exif_orientation_before_face_detection():
    image = Image.new("RGB", (40, 20), "white")
    exif = Image.Exif()
    exif[274] = 6  # rotate 90 degrees clockwise per EXIF
    source = io.BytesIO()
    image.save(source, format="JPEG", exif=exif)
    encoded = base64.b64encode(source.getvalue()).decode("ascii")

    normalized = decode_image(encoded)

    with Image.open(io.BytesIO(normalized)) as result:
        assert result.size == (20, 40)
        assert result.getexif().get(274) is None
