"""Bulk-add templates: nurses|patients|doctors|leads -> clean .xlsx.

Headers = model fields (legacy `_id` nahi — phone se match hoga), ek example
row, enum dropdowns (data validation), Instructions tab.
"""
import io

from openpyxl import Workbook
from openpyxl.worksheet.datavalidation import DataValidation


# ---------------------------------------------------------------- specs
TEMPLATES: dict[str, dict] = {
    "nurses": {
        "sheet": "nurses",
        "headers": [
            "phone", "name", "father_name", "email", "is_active",
            "nurse_type", "qualification", "experience", "aadhaar_number",
            "profile_photo", "verification_status", "police_verification_status",
        ],
        "example": [
            "9876543210", "Sita Devi", "Ramesh", "", "True",
            "GNM", "GNM Nursing", "3 years", "", "", "APPROVED", "PENDING",
        ],
        "dropdowns": {
            "is_active": ["True", "False"],
            "verification_status": ["PENDING", "APPROVED", "REJECTED"],
            "police_verification_status": ["PENDING", "VERIFIED", "FAILED"],
        },
        "instructions": [
            "Phone: 10 digits (6-9 se shuru) — yahi login ID hai.",
            "Password nahi hai — nurse OTP se login karegi.",
            "is_active: True / False dropdown se choose karein.",
            "verification_status: PENDING / APPROVED / REJECTED.",
            "Khali cells = field skip (blank).",
        ],
    },
    "patients": {
        "sheet": "patients",
        "headers": [
            "phone", "name", "age", "gender", "address", "diagnosis",
            "is_active", "service_start", "service_end",
        ],
        "example": [
            "9123456789", "Ravi Kumar", "45", "Male", "Jaipur",
            "Post-op care", "True", "2025-01-01", "",
        ],
        "dropdowns": {
            "is_active": ["True", "False"],
            "gender": ["Male", "Female", "Other"],
        },
        "instructions": [
            "Phone: 10 digits (6-9 se shuru) — yahi login ID hai.",
            "service_end <= aaj => patient CLOSED (discharged) dikhega.",
            "service_end khali ya future => ACTIVE.",
            "Name khali par warning 'Name missing' aayega (record banega).",
        ],
    },
    "doctors": {
        "sheet": "doctors",
        "headers": [
            "phone", "name", "father_name", "email", "is_active",
            "specialization", "qualification", "experience",
        ],
        "example": [
            "9000000010", "Dr. Sen", "", "", "True",
            "General Medicine", "MBBS", "8 years",
        ],
        "dropdowns": {"is_active": ["True", "False"]},
        "instructions": [
            "Phone: 10 digits (6-9 se shuru) — yahi login ID hai.",
            "Khali cells = field skip.",
        ],
    },
    "leads": {
        "sheet": "leads",
        "headers": ["name", "phone", "source", "status", "notes"],
        "example": [
            "Ravi Kumar", "9924216218", "web", "NEW",
            "Caretaker enquiry",
        ],
        "dropdowns": {
            "status": ["NEW", "CONTACTED", "CONVERTED", "LOST"],
        },
        "instructions": [
            "Ek row = ek lead. Multiple numbers: 9924216218/8238522877 "
            "(slash) — pehla number phone, baaki notes mein.",
            "status dropdown: NEW / CONTACTED / CONVERTED / LOST.",
        ],
    },
}


def build_template(kind: str) -> bytes:
    spec = TEMPLATES[kind]
    wb = Workbook()

    # --- instructions tab
    ws = wb.active
    ws.title = "Instructions"
    ws.append([f"WeCare — {kind.upper()} bulk add template"])
    ws.append([])
    ws.append(["Step", "Kya karna hai"])
    ws.append(["1", "Sheet '" + spec["sheet"] + "' mein apna data bharein "
                    "(example row delete kar dein)."])
    ws.append(["2", "Admin > Data Import par ise upload karein."])
    ws.append(["3", "Preview check karein, phir IMPORT type karke confirm."])
    ws.append([])
    ws.append(["Notes"])
    for i, note in enumerate(spec["instructions"], 1):
        ws.append([str(i), note])
    ws.column_dimensions["A"].width = 8
    ws.column_dimensions["B"].width = 90

    # --- data tab
    ws2 = wb.create_sheet(spec["sheet"])
    ws2.append(spec["headers"])
    ws2.append(spec["example"])
    from openpyxl.styles import Font
    for col in ws2.iter_cols(min_row=1, max_row=1):
        for cell in col:
            cell.font = Font(bold=True)

    # dropdowns (data validation)
    headers = spec["headers"]
    for field, options in spec["dropdowns"].items():
        if field not in headers:
            continue
        col_idx = headers.index(field) + 1
        col_letter = ws2.cell(row=1, column=col_idx).column_letter
        dv = DataValidation(
            type="list",
            formula1='"' + ",".join(options) + '"',
            allow_blank=True,
        )
        ws2.add_data_validation(dv)
        dv.add(f"{col_letter}2:{col_letter}5000")

    for i, _ in enumerate(headers, 1):
        ws2.column_dimensions[
            ws2.cell(row=1, column=i).column_letter
        ].width = max(14, len(_) + 4)

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
