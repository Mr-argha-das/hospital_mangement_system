"""Data Import — cleaning & validation (stage b).

Rules (spec): ek hi phone normalizer (auth wala `normalize_phone`), True/False
-> bool, None/blank -> None, ISO dates -> naive UTC datetime, JSON text ->
list/dict, strings trim + internal whitespace collapse. Sensitive fields
(Aadhaar/bank/IFSC/UPI) preview/report mein MASKED (last 4).
"""
import ast
import json
import re
from datetime import date, datetime
from typing import Any

from app.core.security import normalize_phone

# preview/report mein sirf last-4 dikhta hai
MASKED_FIELDS = {
    "aadhaar_number",
    "account_number",
    "ifsc_code",
    "upi_id",
    "bank",  # embedded dict (account/ifsc/upi andar)
}

_TRUE = {"true", "1", "yes"}
_FALSE = {"false", "0", "no"}


class CellError(Exception):
    """Row-level validation error — message report me jata hai (masked)."""


# ---------------------------------------------------------------- cells
def cell_str(v: Any) -> str | None:
    if v is None:
        return None
    if isinstance(v, str):
        s = v.strip()
        if not s or s == "None":
            return None
        return re.sub(r"\s+", " ", s)
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        # Excel numeric phone/name — int hi rahega (float .0 hatao)
        return str(int(v)) if float(v).is_integer() else str(v)
    if isinstance(v, bool):
        return "True" if v else "False"
    return str(v).strip()


def cell_bool(v: Any) -> bool | None:
    if v is None:
        return None
    if isinstance(v, bool):
        return v
    s = (str(v).strip() or "").lower()
    if s in _TRUE:
        return True
    if s in _FALSE:
        return False
    if s in ("", "none"):
        return None
    raise CellError(f"invalid boolean '{str(v)[:20]}'")


def cell_date(v: Any) -> datetime | None:
    """ISO string / date / datetime -> naive UTC datetime."""
    if v is None:
        return None
    if isinstance(v, datetime):
        return v.replace(tzinfo=None)
    if isinstance(v, date):
        return datetime(v.year, v.month, v.day)
    s = str(v).strip()
    if not s or s == "None":
        return None
    # timezone suffix hatao (ISO export: +00:00 / Z)
    s = re.sub(r"(?:z|[+-]\d{2}:?\d{2})$", "", s, flags=re.IGNORECASE)
    for fmt in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d",
                "%d/%m/%Y", "%d-%m-%Y"):
        try:
            dt = datetime.strptime(s.split(".")[0], fmt)
            return dt
        except ValueError:
            continue
    raise CellError(f"invalid date '{s[:20]}'")


def cell_int(v: Any) -> int | None:
    if v is None:
        return None
    if isinstance(v, bool):
        raise CellError("invalid number")
    if isinstance(v, (int, float)):
        return int(v)
    s = str(v).strip()
    if not s or s == "None":
        return None
    try:
        return int(float(s))
    except ValueError:
        raise CellError(f"invalid number '{s[:20]}'")


def cell_json(v: Any) -> Any:
    """JSON text -> list/dict (spec: nested values JSON text hain)."""
    if v is None:
        return None
    if isinstance(v, (list, dict)):
        return v
    s = str(v).strip()
    if not s or s == "None":
        return None
    try:
        out = json.loads(s)
    except (ValueError, TypeError):
        # OLD EXPORT kabhi Python-repr deta hai (single quotes) — safe
        # literal_eval se repair (kabhi code execute nahi hota)
        try:
            out = ast.literal_eval(s)
        except (ValueError, SyntaxError):
            raise CellError("invalid JSON text")
    if isinstance(out, tuple):
        out = list(out)
    if not isinstance(out, (list, dict)):
        raise CellError("expected JSON list/object")
    return out


# ---------------------------------------------------------------- phone
def import_phone(raw: Any) -> str | None:
    """normalize_phone (auth wala) + leading 0 + strict 10-digit 6-9.

    Return None = invalid (row error — kabhi pad/invent nahi).
    """
    s = cell_str(raw)
    if not s:
        return None
    p = normalize_phone(s).replace("+", "")
    # glued numbers / extra prefixes: sirf leading 0 hatao (valid 6-9 se
    # shuru hoti hai, isliye 0 kabhi real number ka hissa nahi)
    if p.startswith("0"):
        p = p.lstrip("0")
    if not (p.isdigit() and len(p) == 10 and p[0] in "6789"):
        return None
    return p


def split_lead_phones(raw: Any) -> tuple[str | None, list[str]]:
    """Lead field: 'a/b/c' -> (first_valid, [baaki valid...])."""
    s = cell_str(raw) or ""
    parts = [x for x in re.split(r"[/,\s]+", s) if x.strip()]
    first: str | None = None
    rest: list[str] = []
    for part in parts:
        p = import_phone(part)
        if p is None:
            continue
        if first is None:
            first = p
        elif p != first and p not in rest:
            rest.append(p)
    return first, rest


# ---------------------------------------------------------------- mask
def mask_value(value: Any) -> Any:
    """Last-4 only (spec: har preview/report/log mein). Blank -> blank."""
    if value is None or value == "":
        return value
    if isinstance(value, dict):
        return {k: mask_value(v) for k, v in value.items()}
    s = str(value)
    if len(s) <= 4:
        return "****"
    return "****" + s[-4:]


def mask_row(values: dict[str, Any]) -> dict[str, Any]:
    """Row display ke liye — sensitive keys mask, baaki as-is (phone preview
    mein dikhta hai sirf duplicate-chooser ke liye; CSV report me mask hota)."""
    out = {}
    for k, v in values.items():
        kl = k.lower()
        if kl in MASKED_FIELDS or kl.startswith("aadhaar"):
            out[k] = mask_value(v)
        else:
            out[k] = v
    return out


def mask_for_csv(values: dict[str, Any]) -> dict[str, Any]:
    """CSV report: phone BHI masked (spec: error reports me PII nahi)."""
    out = mask_row(values)
    for k, v in list(out.items()):
        if k.lower() in ("phone", "alt_phones") and v:
            s = str(v)
            out[k] = ("****" + s[-4:]) if len(s) > 4 else "****"
    return out


# ---------------------------------------------------------------- misc
def looks_like_test_data(values: dict[str, Any]) -> bool:
    """Heuristic warning — row ko drop KABHI nahi (spec rule 6)."""
    for v in values.values():
        if isinstance(v, str):
            s = v.strip().upper()
            if s.startswith("TEST-") or s == "TEST":
                return True
    name = cell_str(values.get("medicine_name") or values.get("name"))
    if name and name.lower() == "yes":
        return True
    return False
