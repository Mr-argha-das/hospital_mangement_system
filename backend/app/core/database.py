"""MongoEngine connection helpers (synchronous driver)."""
from mongoengine import connect, disconnect


def connect_db(**kwargs) -> None:
    """Default alias par connect. Agar pehle se connected hai to skip —
    tests mongomock se pehle connect kar chuke hote hain."""
    from mongoengine.connection import get_connection

    try:
        get_connection("default")
        return
    except Exception:
        pass  # abhi tak koi connection nahi — neeche connect karo

    db = kwargs.pop("db", None)
    host = kwargs.pop("host", None)
    from app.core.config import settings

    connect(
        db=db or settings.MONGO_DB_NAME,
        host=host or settings.MONGO_URI,
        uuidRepresentation="standard",
        **kwargs,
    )


def disconnect_db() -> None:
    try:
        disconnect()
    except Exception:
        pass
