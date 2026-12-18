"""FCM wrapper — firebase-admin LAZY init.

Agar FIREBASE_CREDENTIALS khali/galat hai: warning log + no-op (dev mein app
kabhi crash nahi nahi). Batches of 500. Jo tokens FCM reject kare wo list mein
return — caller delete kar deta hai.

Tests isse mock karte hain (monkeypatch `send_to_tokens`).
"""
import logging
from typing import Iterable

from app.core.config import settings

logger = logging.getLogger("wecare.fcm")

BATCH_SIZE = 500

_app = None
_init_attempted = False


def _get_firebase_app():
    """Lazy init — creds missing to None (no-op mode)."""
    global _app, _init_attempted
    if _app is not None:
        return _app
    if _init_attempted:
        return None
    _init_attempted = True

    if not settings.FIREBASE_CREDENTIALS:
        logger.warning("FIREBASE_CREDENTIALS khali — FCM push dev mein no-op")
        return None
    try:
        import firebase_admin
        from firebase_admin import credentials

        cred = credentials.Certificate(settings.FIREBASE_CREDENTIALS)
        _app = firebase_admin.initialize_app(cred)
        return _app
    except Exception as exc:
        # kabhi crash nahi — sirf warning
        logger.warning("Firebase init fail (%s) — FCM no-op", type(exc).__name__)
        _app = None
        return None


def send_to_tokens(
    tokens: Iterable[str], title: str, body: str, data: dict | None = None
) -> list[str]:
    """Tokens par push bhejo (batches of 500).
    Returns: INVALID tokens (FCM ne reject kiye) — caller ko delete karne hain.
    Creds missing/dev -> no-op, empty list (invalid bhi nahi maane jaate)."""
    tokens = [t for t in tokens if t]
    if not tokens:
        return []
    app = _get_firebase_app()
    if app is None:
        return []  # dev no-op

    from firebase_admin import messaging

    invalid: list[str] = []
    str_data = {str(k): str(v) for k, v in (data or {}).items()}
    send_fn = getattr(messaging, "send_each_for_multicast", None) or messaging.send_multicast

    for i in range(0, len(tokens), BATCH_SIZE):
        batch = tokens[i : i + BATCH_SIZE]
        message = messaging.MulticastMessage(
            notification=messaging.Notification(title=title, body=body),
            tokens=batch,
            data=str_data,
        )
        try:
            response = send_fn(message)
        except Exception as exc:
            logger.warning("FCM batch failed: %s", type(exc).__name__)
            continue
        for idx, res in enumerate(getattr(response, "responses", [])):
            if res.success:
                continue
            code = str(getattr(getattr(res, "exception", None), "code", "") or "")
            if "not-registered" in code or "invalid" in code or "registration-token" in code:
                invalid.append(batch[idx])
    return invalid
