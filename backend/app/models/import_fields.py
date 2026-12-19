"""Data Import — legacy idempotency fields (har imported document par).

Re-upload safety (spec ID strategy):
  `legacy_id`      = source workbook ka `_id` (24-hex text) — upsert key.
  `import_batch_id` = kaun sa ImportBatch ye document laya — rollback sirf
                      us batch ke created docs par chalta hai.
"""
from mongoengine import Document, StringField


class LegacyImport(Document):
    """Abstract base — iske subclasses ko dono fields + indexes milte hain."""

    legacy_id = StringField(null=True)
    import_batch_id = StringField(null=True)

    meta = {
        "abstract": True,
        "indexes": ["legacy_id", "import_batch_id"],
    }
