"""Data Import — safe .xlsx parser (stage a guards).

Rules (spec):
  - sirf `.xlsx` (`.xlsm` reject — macros kabhi execute nahi)
  - zip-bomb guards: unpacked size / entries / per-file caps
  - openpyxl `read_only=True, data_only=True` — formulas kabhi evaluate
    nahi hote (data_only = cached literal, warna None)
  - blank rows skip; source row number track (report me sheet+row)
"""
import io
import zipfile
from dataclasses import dataclass, field
from typing import Any

from openpyxl import load_workbook

# ---------------------------------------------------------------- caps
MAX_UPLOAD_BYTES = 20 * 1024 * 1024          # 20 MB (spec)
MAX_UNCOMPRESSED_BYTES = 100 * 1024 * 1024   # 100 MB unpacked cap
MAX_ZIP_ENTRIES = 200
MAX_ENTRY_BYTES = 50 * 1024 * 1024           # single entry > 50 MB = sus
MAX_SHEETS = 40                              # real file: 27 + 2
MAX_ROWS_PER_SHEET = 20_000
MAX_TOTAL_ROWS = 100_000

_XLSX_EXT = ".xlsx"
_XLSM_EXT = ".xlsm"
_ZIP_MAGIC = b"PK\x03\x04"


class ImportFileError(ValueError):
    """User-facing file error — message UI me jata hai (kabhi PII nahi)."""


# ---------------------------------------------------------------- parsed shapes
@dataclass
class ParsedRow:
    row_number: int               # Excel row (header = row 1)
    values: dict[str, Any]        # header -> raw cell value


@dataclass
class ParsedSheet:
    name: str
    headers: list[str]
    rows: list[ParsedRow]

    @property
    def row_count(self) -> int:
        return len(self.rows)


@dataclass
class ParsedWorkbook:
    sheets: list[ParsedSheet] = field(default_factory=list)

    def get(self, name: str) -> ParsedRow | None:  # pragma: no cover - type aid
        return None

    def sheet(self, name: str) -> ParsedSheet | None:
        key = name.strip().lower()
        for s in self.sheets:
            if s.name.strip().lower() == key:
                return s
        return None


# ---------------------------------------------------------------- guards
def validate_upload(filename: str, data: bytes) -> None:
    """Extension + size + zip structure. Raise ImportFileError = reject."""
    name = (filename or "").strip().lower()
    if name.endswith(_XLSM_EXT):
        raise ImportFileError("Macro-enabled workbook (.xlsm) allowed nahi hai.")
    if not name.endswith(_XLSX_EXT):
        raise ImportFileError("Sirf .xlsx file upload ho sakti hai.")
    if not data:
        raise ImportFileError("File khali hai.")
    if len(data) > MAX_UPLOAD_BYTES:
        raise ImportFileError("File 20 MB se chhoti honi chahiye.")
    if not data.startswith(_ZIP_MAGIC):
        raise ImportFileError("File valid Excel (.xlsx) nahi hai.")
    _check_zip_structure(data)


def _check_zip_structure(data: bytes) -> None:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            infos = zf.infolist()
    except zipfile.BadZipFile:
        raise ImportFileError("File corrupt hai — dobara export karein.")
    if len(infos) > MAX_ZIP_ENTRIES:
        raise ImportFileError("File mein bahut zyada entries hain.")
    total = 0
    for info in infos:
        if info.file_size > MAX_ENTRY_BYTES:
            raise ImportFileError("File ka unpacked size bahut zyada hai.")
        # zip bomb: bahut chhoti zip bahut bada data kholti hai
        if info.file_size > 5 * 1024 * 1024:
            ratio = info.file_size // max(info.compress_size, 1)
            if ratio > 500:
                raise ImportFileError("File ka unpacked size bahut zyada hai.")
        total += info.file_size
    if total > MAX_UNCOMPRESSED_BYTES:
        raise ImportFileError("File ka unpacked size bahut zyada hai.")


# ---------------------------------------------------------------- parse
def parse_workbook(source: str | bytes) -> ParsedWorkbook:
    """Path ya raw bytes se workbook parse (blank rows skip, caps lagu)."""
    if isinstance(source, bytes):
        if not source.startswith(_ZIP_MAGIC):
            raise ImportFileError("File valid Excel (.xlsx) nahi hai.")
        _check_zip_structure(source)
        handle: Any = io.BytesIO(source)
    else:
        handle = source

    try:
        wb = load_workbook(handle, read_only=True, data_only=True)
    except ImportFileError:
        raise
    except Exception:
        raise ImportFileError("File parse nahi ho payi — corrupt hai.")

    try:
        if len(wb.sheetnames) > MAX_SHEETS:
            raise ImportFileError("File mein bahut zyada sheets hain.")
        parsed = ParsedWorkbook()
        total_rows = 0
        for ws in wb.worksheets:
            rows_iter = ws.iter_rows(values_only=True)
            first = next(rows_iter, None)
            headers_raw = list(first) if first else []
            headers: list[str] = []
            seen: set[str] = set()
            for idx, h in enumerate(headers_raw):
                h_txt = (str(h).strip() if h is not None else "")
                if not h_txt or h_txt.lower() in seen:
                    continue  # khali / duplicate header column drop
                seen.add(h_txt.lower())
                headers.append(h_txt)
            rows: list[ParsedRow] = []
            for excel_row, cells in enumerate(rows_iter, start=2):
                if cells is None:
                    continue
                if all(
                    c is None or (isinstance(c, str) and not c.strip())
                    for c in cells
                ):
                    continue  # blank row
                if len(rows) >= MAX_ROWS_PER_SHEET:
                    raise ImportFileError(
                        f"Sheet '{ws.title}' mein bahut zyada rows hain."
                    )
                values: dict[str, Any] = {}
                for j, h in enumerate(headers):
                    values[h] = cells[j] if j < len(cells) else None
                rows.append(ParsedRow(row_number=excel_row, values=values))
                total_rows += 1
                if total_rows > MAX_TOTAL_ROWS:
                    raise ImportFileError("File mein bahut zyada rows hain.")
            parsed.sheets.append(
                ParsedSheet(name=ws.title, headers=headers, rows=rows)
            )
        return parsed
    finally:
        try:
            wb.close()
        except Exception:  # pragma: no cover
            pass
