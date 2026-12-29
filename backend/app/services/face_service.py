"""Face attendance service — enroll/delete/status/history + PUNCH RULES.

Punch rules EXACTLY prompt ke order mein (fail-fast), aur har failure
`FacePunchLog` mein logged (audit/fraud review). Rate-limit entry-guard hai
(warna face-mismatch wale attempts rule 7 par fail hokar 429 tak kabhi
pahunchte hi nahi — minimum test isi behaviour ko maangta hai).

PRIVACY: embeddings kabhi response mein nahi, logs mein base64 kabhi nahi.
"""
import logging
from datetime import date, datetime, timedelta, timezone

from fastapi import HTTPException

from app.core.config import settings
from app.models.nurse import NurseAttendance, NurseFaceTemplate, NurseProfile
from app.models.user import User
from app.services import attendance_service as att_svc
from app.services.face_engine import (
    FaceEngineError,
    ImageDecodeError,
    MultipleFacesError,
    NoFaceError,
    decode_image,
    get_face_matcher,
)

logger = logging.getLogger("wecare.face")

ENROLL_POSES = 6
RATE_LIMIT_MAX_FAILURES = 5
RATE_LIMIT_WINDOW_SECONDS = 600  # 10 minute
STALE_AFTER_SECONDS = 600        # 10 minute (admin live map)


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _log_punch(
    nurse: User,
    action: str,
    success: bool,
    reason: str | None = None,
    score: float | None = None,
    latitude: float | None = None,
    longitude: float | None = None,
) -> None:
    """FacePunchLog row — sirf metadata, KABHI image/embedding nahi."""
    from app.models.nurse import FacePunchLog

    FacePunchLog(
        nurse=nurse,
        action=action,
        success=success,
        reason=reason,
        score=score,
        latitude=latitude,
        longitude=longitude,
    ).save()
    # log line mein bhi sirf metadata (rule: no base64 in logs)
    logger.info(
        "face_punch nurse=%s action=%s success=%s reason=%s score=%s",
        str(nurse.id), action, success, reason,
        round(score, 3) if score is not None else None,
    )


# ---------------------------------------------------------------- status / enroll
def status(user: User) -> dict:
    template = NurseFaceTemplate.objects(nurse=user).first()
    if template is None:
        return {"enrolled": False, "enrolled_at": None, "poses": 0}
    return {
        "enrolled": True,
        "enrolled_at": template.enrolled_at,
        "poses": len(template.embeddings),
        # NOTE: embeddings KABHI return nahi
    }


def enroll(user: User, images: list[str]) -> dict:
    """Exactly 6 images, har ek = ek chehra, sab consistent (ek hi insaan).
    Purana template OVERWRITE ho jata hai. Raw photos store kabhi nahi."""
    profile = NurseProfile.objects(user=user).first()
    if profile is None:
        raise HTTPException(status_code=404, detail="Nurse profile not found")

    matcher = get_face_matcher()
    threshold = settings.FACE_MATCH_THRESHOLD

    embeddings: list[list[float]] = []
    for idx, image in enumerate(images):
        try:
            raw = decode_image(image)
        except ImageDecodeError as exc:
            raise HTTPException(status_code=422, detail=f"Image {idx + 1}: {exc}")
        try:
            embeddings.append(matcher.embed(raw))
        except MultipleFacesError:
            raise HTTPException(
                status_code=422,
                detail=(
                    f"Image {idx + 1}: multiple faces detected. Keep only one face "
                    "visible, centered, and well lit; if only one face is present, "
                    "move closer and retake this photo."
                ),
            )
        except NoFaceError:
            raise HTTPException(status_code=422, detail=f"Image {idx + 1}: no face found")
        except FaceEngineError as exc:
            raise HTTPException(status_code=503, detail=f"Face engine error: {exc}")

    # Only compare cross-pose identity when the engine provides real identity
    # embeddings. Haar pixel vectors change with pose/lighting and incorrectly
    # label the same person's different poses as different people.
    if getattr(matcher, "supports_enrollment_consistency", True):
        for i in range(len(embeddings)):
            for j in range(i + 1, len(embeddings)):
                sim = matcher.similarity(embeddings[i], embeddings[j])
                if sim < threshold:
                    raise HTTPException(
                        status_code=422,
                        detail="Enrollment images look like different people — "
                        f"poses {i + 1} and {j + 1} do not match",
                    )

    template = NurseFaceTemplate.objects(nurse=user).first()
    if template is None:
        template = NurseFaceTemplate(nurse=user)
    else:
        template.updated_at = utcnow()
    template.embeddings = embeddings
    template.engine = settings.FACE_ENGINE
    template.save()
    return {
        "detail": "Face enrolled",
        "poses": len(embeddings),
        "enrolled_at": template.enrolled_at,
    }


def delete_enroll(user: User) -> dict:
    template = NurseFaceTemplate.objects(nurse=user).first()
    if template is None:
        raise HTTPException(status_code=404, detail="Not enrolled")
    template.delete()
    return {"detail": "Face enrollment removed — re-enroll before the next punch"}


# ---------------------------------------------------------------- punch rules
def punch(user: User, payload) -> dict:
    """Rule order (fail-fast + har failure logged):

    0. Rate limit: 5 failed attempts / 10 min -> 429 (entry guard)
    1. APPROVED verification + verified signature -> 403
    2. Face enrolled -> 403
    3. Active duty -> 400
    4. GPS present + accuracy <= 1000m -> 422
    5. Duty coordinates ke andar radius (ATTENDANCE_RADIUS_METERS) -> 422
    6. Liveness -> 403
    7. Face match (best similarity >= threshold) -> 403
    8. State machine: in/out order -> 409
    9. Success: attendance + duty sync (method=FACE) + log
    """
    from app.models.nurse import FacePunchLog

    action = payload.action
    lat, lng, acc, addr = payload.latitude, payload.longitude, payload.accuracy, payload.address

    # --- 0. rate limit (entry guard) ---
    window_start = utcnow() - timedelta(seconds=RATE_LIMIT_WINDOW_SECONDS)
    failures = FacePunchLog.objects(
        nurse=user, success=False, created_at__gte=window_start
    ).count()
    if failures >= RATE_LIMIT_MAX_FAILURES:
        _log_punch(user, action, False, reason="rate_limited", latitude=lat, longitude=lng)
        raise HTTPException(
            status_code=429,
            detail="Too many failed attempts — try again after 10 minutes",
        )

    # --- 1. verification gates (check-in wale hi) ---
    profile = NurseProfile.objects(user=user).first()
    if profile is None:
        raise HTTPException(status_code=404, detail="Nurse profile not found")
    if profile.verification_status != "APPROVED":
        _log_punch(user, action, False, reason="not_approved", latitude=lat, longitude=lng)
        raise HTTPException(status_code=403, detail="Nurse verification is not approved yet")
    if not profile.digital_signature_verify:
        _log_punch(
            user, action, False, reason="signature_not_verified", latitude=lat, longitude=lng
        )
        raise HTTPException(status_code=403, detail="Digital signature is not verified yet")

    # --- 2. enrolled? ---
    template = NurseFaceTemplate.objects(nurse=user).first()
    if template is None or not template.embeddings:
        _log_punch(user, action, False, reason="not_enrolled", latitude=lat, longitude=lng)
        raise HTTPException(status_code=403, detail="Face not enrolled — enroll first")

    # --- 3. active duty? ---
    duty = att_svc.get_active_duty(user)
    if duty is None:
        _log_punch(user, action, False, reason="no_active_duty", latitude=lat, longitude=lng)
        raise HTTPException(status_code=400, detail="No active duty found")

    # --- 4. GPS required + accuracy <= 1000m ---
    if lat is None or lng is None or acc is None:
        _log_punch(user, action, False, reason="gps_missing")
        raise HTTPException(
            status_code=422, detail="Share location (enable GPS and punch in)"
        )
    if acc > att_svc.MAX_GPS_ACCURACY_METERS:
        _log_punch(user, action, False, reason="gps_accuracy_low", latitude=lat, longitude=lng)
        raise HTTPException(status_code=422, detail="Turn on precise location")

    # --- 5. radius check (agar duty ke coordinates hain) ---
    distance_m: float | None = None
    if duty.latitude is not None and duty.longitude is not None:
        distance_m = att_svc.haversine_m(lat, lng, duty.latitude, duty.longitude)
        if distance_m > settings.ATTENDANCE_RADIUS_METERS:
            _log_punch(
                user, action, False, reason="outside_radius",
                latitude=lat, longitude=lng,
            )
            raise HTTPException(
                status_code=422,
                detail=(
                    f"Duty location se {distance_m:.0f}m door hain "
                    f"(limit {settings.ATTENDANCE_RADIUS_METERS:.0f}m) — "
                    "wahan pahunch kar punch karein"
                ),
            )

    # --- image decode (base64 -> clean bytes; EXIF strip) ---
    try:
        image_bytes = decode_image(payload.image)
    except ImageDecodeError as exc:
        _log_punch(user, action, False, reason="invalid_image", latitude=lat, longitude=lng)
        raise HTTPException(status_code=422, detail=str(exc))

    matcher = get_face_matcher()

    # --- 6. liveness ---
    try:
        if not matcher.liveness_ok(image_bytes):
            _log_punch(user, action, False, reason="liveness_failed", latitude=lat, longitude=lng)
            raise HTTPException(status_code=403, detail="Liveness check failed")
    except FaceEngineError as exc:
        raise HTTPException(status_code=503, detail=f"Face engine error: {exc}")

    # --- 7. face match (best of stored embeddings) ---
    try:
        embedding = matcher.embed(image_bytes)
    except MultipleFacesError:
        _log_punch(user, action, False, reason="multiple_faces", latitude=lat, longitude=lng)
        raise HTTPException(status_code=422, detail="Each photo must contain exactly one face")
    except NoFaceError:
        _log_punch(user, action, False, reason="no_face", latitude=lat, longitude=lng)
        raise HTTPException(status_code=422, detail="No face found in photo")
    except FaceEngineError as exc:
        raise HTTPException(status_code=503, detail=f"Face engine error: {exc}")

    best_score = max(
        matcher.similarity(embedding, stored) for stored in template.embeddings
    )
    if best_score < settings.FACE_MATCH_THRESHOLD:
        _log_punch(
            user, action, False, reason="face_mismatch",
            score=best_score, latitude=lat, longitude=lng,
        )
        raise HTTPException(
            status_code=403,
            detail=f"Face match failed (score {best_score:.2f}, "
            f"limit {settings.FACE_MATCH_THRESHOLD})",
        )

    # --- 8. state machine ---
    today_att = att_svc.get_today_attendance(user)
    if action == "in":
        if today_att is not None and today_att.punch_in_at is not None:
            _log_punch(
                user, action, False, reason="already_punched_in",
                score=best_score, latitude=lat, longitude=lng,
            )
            raise HTTPException(status_code=409, detail="Today's punch-in already completed")
        att = att_svc.apply_check_in(
            user, duty, method="FACE",
            latitude=lat, longitude=lng, accuracy=acc, address=addr,
            face_score=best_score,
        )
        punch_time = att.punch_in_at
    else:  # action == "out" (Literal guaranteed)
        if today_att is None or today_att.punch_in_at is None:
            _log_punch(
                user, action, False, reason="no_punch_in",
                score=best_score, latitude=lat, longitude=lng,
            )
            raise HTTPException(status_code=409, detail="No punch-in found — punch in first")
        if today_att.punch_out_at is not None:
            _log_punch(
                user, action, False, reason="already_punched_out",
                score=best_score, latitude=lat, longitude=lng,
            )
            raise HTTPException(status_code=409, detail="Today's punch-out already completed")
        att = att_svc.apply_check_out(
            user, duty, method="FACE",
            latitude=lat, longitude=lng, accuracy=acc, address=addr,
            face_score=best_score,
        )
        punch_time = att.punch_out_at

    # --- 9. success log ---
    _log_punch(
        user, action, True, reason=None, score=best_score,
        latitude=lat, longitude=lng,
    )
    return {
        "status": "success",
        "action": action,
        "time": punch_time,
        "face_score": best_score,
        "distance_m": round(distance_m, 1) if distance_m is not None else None,
    }


# ---------------------------------------------------------------- history
def history(user: User, month: str) -> dict:
    """month = YYYY-MM (router already pattern-validate karta hai).
    Records = attendance rows; summary = present/completed/failed counts."""
    year, mon = map(int, month.split("-"))
    start = date(year, mon, 1)
    end = date(year + 1, 1, 1) if mon == 12 else date(year, mon + 1, 1)

    rows = NurseAttendance.objects(
        nurse=user, date__gte=start, date__lt=end
    ).order_by("date")

    records = [
        {
            "date": r.date,
            "punch_in_at": r.punch_in_at,
            "punch_out_at": r.punch_out_at,
            "method": r.method,
            "face_score": r.face_score,
            "latitude": r.latitude,
            "longitude": r.longitude,
            "accuracy": r.accuracy,
            "address": r.address,
            "device_info": r.device_info,
            # embeddings nahi — kabhi nahi
        }
        for r in rows
    ]

    from app.models.nurse import FacePunchLog

    failed = FacePunchLog.objects(
        nurse=user,
        success=False,
        created_at__gte=datetime(year, mon, 1),
        created_at__lt=datetime(end.year, end.month, 1),
    ).count()

    return {
        "month": month,
        "records": records,
        "summary": {
            "days_present": sum(1 for r in records if r["punch_in_at"]),
            "days_completed": sum(
                1 for r in records if r["punch_in_at"] and r["punch_out_at"]
            ),
            "failed_attempts": failed,
        },
    }
