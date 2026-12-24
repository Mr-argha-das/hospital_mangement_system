"""Private storage for uploaded nurse documents."""
from pathlib import Path
from uuid import uuid4

from fastapi import HTTPException

MAX_NURSE_DOCUMENT_BYTES = 10 * 1024 * 1024


def store_private_nurse_document(upload) -> str | None:
    """Validate and persist an UploadFile under the non-public private_uploads tree."""
    if upload is None or not getattr(upload, "filename", ""):
        return None
    ext = Path(upload.filename.lower()).suffix
    allowed = {".pdf", ".png", ".jpg", ".jpeg", ".webp"}
    if ext not in allowed:
        raise HTTPException(status_code=400, detail="Choose a PDF, PNG, JPEG or WebP file")
    content = upload.file.read(MAX_NURSE_DOCUMENT_BYTES + 1)
    if not content:
        raise HTTPException(status_code=400, detail="The selected file is empty")
    if len(content) > MAX_NURSE_DOCUMENT_BYTES:
        raise HTTPException(status_code=400, detail="Document must be 10 MB or smaller")
    signatures = {
        ".pdf": content.startswith(b"%PDF-"),
        ".png": content.startswith(b"\x89PNG\r\n\x1a\n"),
        ".jpg": content.startswith(b"\xff\xd8\xff"),
        ".jpeg": content.startswith(b"\xff\xd8\xff"),
        ".webp": len(content) >= 12 and content[:4] == b"RIFF" and content[8:12] == b"WEBP",
    }
    if not signatures[ext]:
        raise HTTPException(status_code=400, detail="File content does not match its type")
    app_dir = Path(__file__).resolve().parents[1]
    relative = f"nurse_documents/{uuid4().hex}{ext}"
    target = app_dir / "private_uploads" / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(content)
    return f"private:{relative}"
