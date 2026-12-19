"""Data Import — stage (a): parser guards + sheet detection + ImportBatch.

Covered: extension/macros/size/zip-bomb guards, blank-row skip + row numbers,
formula kabhi evaluate nahi, detection statuses (matched/never/no_model/
unknown), missing/unexpected columns, legacy fields, RUNNING lock.
"""
import pytest

from app.models.import_batch import ImportBatch
from app.models.user import User
from app.services.import_service import parser
from app.services.import_service.parser import (
    ImportFileError,
    parse_workbook,
    validate_upload,
)
from app.services.import_service.sheets import (
    STATUS_MATCHED,
    STATUS_NEVER,
    STATUS_NO_MODEL,
    STATUS_UNKNOWN,
    detect_sheets,
)
from tests.xlsx_fixtures import make_formula_workbook_bytes, make_workbook_bytes

OID = "a" * 24


def _sample_sheets() -> dict:
    return {
        "user": [
            ["_id", "role", "phone", "name"],
            [OID, "NURSE", "9876543210", "Sita"],
            [ "b" * 24, "PATIENT", "9123456789", "Ravi"],
            [None, None, None, None],           # blank row -> skip
            [ "c" * 24, "DOCTOR", "9000000010", "Dr Sen"],
        ],
        "patient_profile": [
            ["_id", "user", "service_end"],     # 'user' required present
            [ "d" * 24, OID, "2024-01-01"],
        ],
        "pending_otp": [
            ["_id", "phone"],
            [ "e" * 24, "9876543210"],
        ],
        "about_us": [
            ["_id", "body_html"],
            [ "f" * 24, "<p>hi</p>"],
        ],
        "README": [
            ["note"],
            ["export of hms_db10"],
        ],
        "random_sheet": [
            ["foo"],
            ["bar"],
        ],
    }


# ---------------------------------------------------------------- guards
def test_validate_rejects_wrong_extensions():
    with pytest.raises(ImportFileError, match="xlsm"):
        validate_upload("old.xlsm", b"PK\x03\x04xxxx")
    with pytest.raises(ImportFileError, match="xlsx"):
        validate_upload("old.xls", b"PK\x03\x04xxxx")
    with pytest.raises(ImportFileError, match="xlsx"):
        validate_upload("photo.png", b"PK\x03\x04xxxx")


def test_validate_rejects_oversized():
    with pytest.raises(ImportFileError, match="20 MB"):
        validate_upload("big.xlsx", b"A" * (parser.MAX_UPLOAD_BYTES + 1))


def test_validate_rejects_non_zip_and_corrupt():
    with pytest.raises(ImportFileError, match="valid Excel"):
        validate_upload("fake.xlsx", b"not a zip at all")
    with pytest.raises(ImportFileError, match="corrupt"):
        validate_upload("fake.xlsx", b"PK\x03\x04not-really-a-zipfile")


def test_validate_rejects_zip_bomb(monkeypatch):
    """Unpacked-size cap chhota karo -> real workbook reject."""
    data = make_workbook_bytes(_sample_sheets())
    monkeypatch.setattr(parser, "MAX_UNCOMPRESSED_BYTES", 500)
    with pytest.raises(ImportFileError, match="unpacked"):
        validate_upload("bomb.xlsx", data)


def test_validate_accepts_good_file():
    data = make_workbook_bytes(_sample_sheets())
    validate_upload("ok.xlsx", data)  # raise nahi karna


def test_too_many_sheets_rejected():
    sheets = {f"s{i}": [["a"], ["b"]] for i in range(parser.MAX_SHEETS + 1)}
    with pytest.raises(ImportFileError, match="sheets"):
        parse_workbook(make_workbook_bytes(sheets))


# ---------------------------------------------------------------- parse
def test_blank_rows_skipped_with_source_row_numbers():
    parsed = parse_workbook(make_workbook_bytes(_sample_sheets()))
    user = parsed.sheet("user")
    assert user is not None
    assert user.row_count == 3          # blank row drop
    # header=row1 -> data rows 2,3, then blank 4, then row 5
    assert [r.row_number for r in user.rows] == [2, 3, 5]
    assert user.rows[0].values["name"] == "Sita"


def test_formula_never_evaluated():
    parsed = parse_workbook(make_formula_workbook_bytes())
    row = parsed.sheet("user").rows[0]
    # data_only=True + no cached value -> None (kabhi compute nahi hua)
    assert row.values["calc"] is None


# ---------------------------------------------------------------- detection
def test_detect_statuses():
    parsed = parse_workbook(make_workbook_bytes(_sample_sheets()))
    det = {d.name: d for d in detect_sheets(parsed)}

    assert det["user"].status == STATUS_MATCHED
    assert det["user"].entity == "User"
    assert det["user"].default_selected is True

    assert det["pending_otp"].status == STATUS_NEVER
    assert det["pending_otp"].default_selected is False

    assert det["about_us"].status == STATUS_NO_MODEL
    assert "Open Question" in det["about_us"].skip_reason

    assert det["README"].status == STATUS_UNKNOWN
    assert det["random_sheet"].status == STATUS_UNKNOWN
    assert det["README"].default_selected is False

    assert det["user"].row_count == 3
    assert det["patient_profile"].row_count == 1


def test_detect_missing_and_unexpected_columns():
    sheets = {
        "patient_profile": [
            ["_id", "user", "totally_new_col"],   # required 'user' present
            [OID, OID, "x"],
        ],
        "nurse_duty": [
            ["_id", "nurse"],                     # 'patient' missing!
            [OID, OID],
        ],
    }
    det = {d.name: d for d in detect_sheets(parse_workbook(make_workbook_bytes(sheets)))}
    assert det["patient_profile"].missing_columns == []
    assert det["patient_profile"].unexpected_columns == ["totally_new_col"]
    assert det["nurse_duty"].missing_columns == ["patient"]


def test_detect_is_case_insensitive_on_sheet_names():
    sheets = {"User": [["_id", "role", "phone"], [OID, "NURSE", "9876543210"]]}
    det = detect_sheets(parse_workbook(make_workbook_bytes(sheets)))
    assert det[0].status == STATUS_MATCHED


# ---------------------------------------------------------------- ImportBatch
def test_import_batch_defaults_and_lock():
    assert ImportBatch.running() is None
    b = ImportBatch(file_name="x.xlsx", file_hash="h" * 64).save()
    assert b.status == ImportBatch.STATUS_QUEUED
    assert b.created_count == 0 and b.error_count == 0
    b.status = ImportBatch.STATUS_RUNNING
    b.save()
    lock = ImportBatch.running()
    assert lock is not None and lock.id == b.id
    b.status = ImportBatch.STATUS_DONE
    b.save()
    assert ImportBatch.running() is None


def test_legacy_fields_on_imported_models():
    u = User(
        role="PATIENT",
        phone="9876543210",
        legacy_id=OID,
        import_batch_id="batch-1",
    ).save()
    got = User.objects(legacy_id=OID).first()
    assert got is not None and got.id == u.id
    assert got.import_batch_id == "batch-1"
