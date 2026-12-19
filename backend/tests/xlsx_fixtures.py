"""Shared xlsx fixture builder — Data Import tests (parser, dry-run, importer).

Spec: chhota workbook jo har data quirk reproduce karega (stage b mein bada
fixture yahin se banega).
"""
import io
from typing import Any

from openpyxl import Workbook


def make_workbook_bytes(sheets: dict[str, list[list[Any]]]) -> bytes:
    """sheets = {sheet_name: [[header...], [row...], ...]} -> .xlsx bytes."""
    wb = Workbook()
    wb.remove(wb.active)
    for name, rows in sheets.items():
        ws = wb.create_sheet(title=name)
        for row in rows:
            ws.append(row)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def make_formula_workbook_bytes() -> bytes:
    """Cell mein formula — data_only read par value None aani chahiye."""
    wb = Workbook()
    ws = wb.active
    ws.title = "user"
    ws.append(["_id", "role", "phone", "calc"])
    ws.append(["a" * 24, "NURSE", "9876543210", "=1+1"])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
