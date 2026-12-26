"""PDF generation — reportlab: bill, payslip, consent.

RULE 5: money INTEGER PAISE aata hai — yahan sirf display ke liye "Rs." string.
Har function bytes return karta hai (caller file ya response mein lagata hai).

Consent ke do hashes hote hain (chicken-egg clear karne ke liye):
  - FOOTER mein CONTENT hash (terms+data ka sha256) — document integrity ke liye.
  - `pdf_sha256` = final PDF file ka sha256 — tamper check ke liye (DB mein store).
"""
import hashlib
import io
from datetime import datetime
from html.parser import HTMLParser
from xml.sax.saxutils import escape as xml_escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

PRIMARY = colors.HexColor("#176B5B")
DANGER = colors.HexColor("#D64545")
SUCCESS = colors.HexColor("#23815B")
LIGHT = colors.HexColor("#EAF6F2")

_STYLES = None


def _styles() -> dict:
    global _STYLES
    if _STYLES is None:
        base = getSampleStyleSheet()
        _STYLES = {
            "title": ParagraphStyle(
                "t", parent=base["Title"], textColor=PRIMARY, fontSize=18, spaceAfter=2
            ),
            "h": ParagraphStyle(
                "h", parent=base["Heading3"], textColor=PRIMARY, fontSize=12, spaceBefore=8
            ),
            "small": ParagraphStyle("s", parent=base["Normal"], fontSize=8),
            "normal": ParagraphStyle("n", parent=base["Normal"], fontSize=10),
        }
    return _STYLES


def format_paise(paise: int) -> str:
    """50000 -> 'Rs. 500.00' (₹ glyph standard fonts mein nahi chalta — isliye 'Rs.')"""
    return f"Rs. {int(paise) / 100:,.2f}"


class _TermsTextExtractor(HTMLParser):
    """Convert the allowlisted terms HTML snapshot to safe PDF paragraph text."""

    _BLOCKS = {"p", "div", "h1", "h2", "h3", "h4", "h5", "li", "blockquote"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag == "br":
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in self._BLOCKS:
            self.parts.append("\n")

    def handle_data(self, data):
        self.parts.append(data)


def _terms_as_pdf_text(markup: str) -> str:
    parser = _TermsTextExtractor()
    parser.feed(markup or "")
    text = "".join(parser.parts).strip()
    return xml_escape(text).replace("\n", "<br/>")


def _company_block(company) -> list:
    s = _styles()
    lines = [Paragraph(f"<b>{company.company_name or 'WeCare HMS'}</b>", s["title"])]
    details = " · ".join(
        x for x in [company.company_address, company.company_phone, company.company_email] if x
    )
    if details:
        lines.append(Paragraph(details, s["small"]))
    lines.append(Spacer(1, 4 * mm))
    return lines


def _build(story: list, meta_title: str) -> bytes:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf, pagesize=A4,
        leftMargin=18 * mm, rightMargin=18 * mm, topMargin=15 * mm, bottomMargin=15 * mm,
        title=meta_title,
    )
    doc.build(story)
    return buf.getvalue()


def _money_rows(rows: list[tuple[str, int]], header: str = "") -> Table:
    data = []
    if header:
        data.append([header, "Amount"])
    for label, amount in rows:
        data.append([label, format_paise(amount)])
    t = Table(data, colWidths=[120 * mm, 50 * mm])
    t.setStyle(
        TableStyle(
            [
                ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                ("BACKGROUND", (0, 0), (-1, 0), LIGHT),
                ("ALIGN", (1, 1), (1, -1), "RIGHT"),
                ("FONTSIZE", (0, 0), (-1, -1), 9),
            ]
        )
    )
    return t


# ---------------------------------------------------------------- bill
def build_bill_pdf(bill, patient_name: str, patient_phone: str | None, company) -> bytes:
    """Company header + patient + items table + totals + PAID/UNPAID stamp."""
    s = _styles()
    story = _company_block(company)
    stamp_color = SUCCESS if bill.status == "PAID" else DANGER
    story.append(
        Paragraph(f"PATIENT BILL — {bill.bill_no}", s["title"])
    )
    story.append(
        Paragraph(
            f"<font color='{stamp_color.hexval()}'><b>{bill.status}</b></font>"
            f" &nbsp;&nbsp; Period: {bill.period_from} to {bill.period_to}",
            s["normal"],
        )
    )
    story.append(Spacer(1, 3 * mm))
    story.append(Paragraph("Patient", s["h"]))
    story.append(
        Paragraph(
            f"Name: <b>{patient_name}</b>"
            + (f" &nbsp; Phone: {patient_phone}" if patient_phone else ""),
            s["normal"],
        )
    )
    story.append(Spacer(1, 3 * mm))
    story.append(Paragraph("Items", s["h"]))

    rows = [["#", "Description", "Qty", "Rate", "Amount"]]
    for i, item in enumerate(bill.items, 1):
        rows.append(
            [
                str(i),
                item.description,
                f"{item.qty:g}",
                format_paise(item.rate),
                format_paise(item.amount),
            ]
        )
    t = Table(rows, colWidths=[10 * mm, 75 * mm, 20 * mm, 32 * mm, 33 * mm])
    t.setStyle(
        TableStyle(
            [
                ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                ("BACKGROUND", (0, 0), (-1, 0), PRIMARY),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("ALIGN", (3, 1), (-1, -1), "RIGHT"),
                ("FONTSIZE", (0, 0), (-1, -1), 9),
            ]
        )
    )
    story.append(t)
    story.append(Spacer(1, 3 * mm))
    story.append(
        _money_rows(
            [
                ("Subtotal", bill.subtotal),
                ("Discount", -bill.discount),
                ("Tax", bill.tax),
                ("TOTAL", bill.total),
            ]
        )
    )
    story.append(Spacer(1, 4 * mm))
    story.append(
        Paragraph(
            f"Generated: {datetime.utcnow().strftime('%Y-%m-%d %H:%M')} UTC",
            s["small"],
        )
    )
    return _build(story, f"Bill {bill.bill_no}")


# ---------------------------------------------------------------- payslip
def build_payslip_pdf(salary, nurse_name: str, present_days: int, company) -> bytes:
    """Earnings + deductions + net + attendance summary + company header."""
    s = _styles()
    story = _company_block(company)
    story.append(Paragraph(f"SALARY SLIP — {salary.month}", s["title"]))
    story.append(Paragraph(f"Name: <b>{nurse_name}</b>", s["normal"]))
    story.append(Paragraph(f"Status: <b>{salary.status}</b>", s["normal"]))
    story.append(Spacer(1, 3 * mm))

    story.append(Paragraph("Earnings", s["h"]))
    story.append(_money_rows([("Base ({0} present days)".format(present_days), salary.base), ("Bonus", salary.bonus)]))
    story.append(Spacer(1, 3 * mm))
    story.append(Paragraph("Deductions", s["h"]))
    story.append(_money_rows([("Advance", salary.advance), ("Other deductions", salary.deductions)]))
    story.append(Spacer(1, 3 * mm))
    story.append(
        _money_rows([("NET PAY", salary.net)])
    )
    story.append(Spacer(1, 3 * mm))
    story.append(Paragraph("Attendance summary", s["h"]))
    story.append(Paragraph(f"Present days in {salary.month}: <b>{present_days}</b>", s["normal"]))
    if salary.status == "PAID" and salary.payment_mode:
        story.append(
            Paragraph(
                f"Paid via: <b>{salary.payment_mode}</b>"
                + (f" (ref: {salary.payment_reference})" if salary.payment_reference else ""),
                s["normal"],
            )
        )
    story.append(Spacer(1, 4 * mm))
    story.append(
        Paragraph(datetime.utcnow().strftime("%Y-%m-%d %H:%M") + " UTC", s["small"])
    )
    return _build(story, f"Payslip {salary.month}")


# ---------------------------------------------------------------- consent
def consent_content_hash(consent) -> str:
    """Content hash (terms+data) — footer mein print hota hai."""
    payload = (
        f"{consent.nurse.id}|{consent.shift_type}|{consent.duty_hours}|{consent.salary}"
        f"|{consent.payment_mode}|{consent.salary_date}|{consent.accepted_terms}"
        f"|{consent.accepted_duty}|{consent.accepted_payment}|{consent.terms_html or ''}"
        f"|{consent.signed_at}"
    )
    return hashlib.sha256(payload.encode()).hexdigest()


def build_consent_pdf(consent, nurse_name: str, company, signature_bytes: bytes | None) -> bytes:
    """Terms + selected fields + 3 acceptances + DRAWN signature + timestamp
    + content hash footer."""
    s = _styles()
    story = _company_block(company)
    story.append(Paragraph("NURSE CONSENT FORM", s["title"]))
    story.append(Paragraph(f"Nurse: <b>{nurse_name}</b>", s["normal"]))
    story.append(Spacer(1, 3 * mm))

    story.append(Paragraph("Terms", s["h"]))
    saved_terms = _terms_as_pdf_text(consent.terms_html or "")
    if not saved_terms:
        saved_terms = (
            "Main bataya gaya duty shift, working hours, salary aur payment mode "
            "padh kar samajh gayi/gaya hoon aur un terms ko sweekar karta/karti hoon. "
            "Di gayi jaankari sahi hai aur meri sehmati sweekar hai."
        )
    story.append(Paragraph(saved_terms, s["normal"]))
    story.append(Spacer(1, 3 * mm))
    story.append(
        _money_rows(
            [
                ("Salary ({0} duty hours, shift {1})".format(consent.duty_hours, consent.shift_type), consent.salary or 0),
            ],
            header="Consent details",
        )
    )
    story.append(
        Paragraph(
            f"Payment mode: <b>{consent.payment_mode}</b> &nbsp;|&nbsp; "
            f"Salary date: <b>{consent.salary_date}</b>",
            s["normal"],
        )
    )
    story.append(Spacer(1, 3 * mm))
    story.append(Paragraph("Acceptances", s["h"]))
    for label, flag in [
        ("Terms accepted", consent.accepted_terms),
        ("Duty rules accepted", consent.accepted_duty),
        ("Payment terms accepted", consent.accepted_payment),
    ]:
        mark = "✔" if flag else "✘"
        story.append(Paragraph(f"{mark} {label}", s["normal"]))

    story.append(Spacer(1, 4 * mm))
    story.append(Paragraph("Signature", s["h"]))
    if signature_bytes:
        from reportlab.platypus import Image as RLImage

        try:
            img = RLImage(io.BytesIO(signature_bytes), width=60 * mm, height=25 * mm)
            story.append(img)
        except Exception:
            story.append(Paragraph("(signature image on file)", s["normal"]))
    else:
        story.append(Paragraph("(signature image on file)", s["normal"]))
    story.append(
        Paragraph(
            f"Signed at: <b>{consent.signed_at}</b>", s["normal"]
        )
    )
    story.append(Spacer(1, 5 * mm))
    story.append(
        Paragraph(
            f"Document content hash (sha256): {consent_content_hash(consent)}",
            s["small"],
        )
    )
    return _build(story, "Nurse Consent")
