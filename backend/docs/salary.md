# Salary Rules — WeCare HMS

Saara paisa **integer PAISE** (rule 5): ₹500 = `50000`. API contract mein bhi paise.

## Formula (pure function — `services/salary_service.py::calculate_salary`)

```
base        = present_days × per_day_rate
net         = base − advance − deductions + bonus
```

| Component      | Source                                                   |
|----------------|----------------------------------------------------------|
| present_days   | Us month ki `NurseAttendance` rows jahan `punch_in_at` set (unique nurse+date) |
| per_day_rate   | Nurse ki **latest** `NurseDuty.price_perday` (PAISE)     |
| advance        | Nurse ka advance request ya admin-adjusted (PAISE)       |
| deductions     | Admin-entered (PAISE)                                    |
| bonus          | Admin-entered (PAISE)                                    |

- **Absences**: bill hi nahi hoti (sirf present days × rate).
- **Net negative**: allowed (advance > base) — clamp nahi (admin ko dikhe).
- Half-day / overtime / late rules **nahi diye gaye** → Open Questions (v1 mein nahi).

## Lifecycle (NurseSalary, unique per nurse+month)

```
PENDING ──approve advance──> APPROVED ──mark paid──> PAID
   │                            │
   └──reject advance──> REJECTED (advance = 0, dobara request allowed)
```

- **Generate (admin)**: month ki attendance wali har nurse ke liye row —
  **idempotent** (nurse+month unique): dobara chalane par duplicate nahi,
  sirf earnings (base/bonus/net) refresh hote hain; advance/deductions/status/
  payment untouched. Zero-attendance month → koi row nahi.
- **Advance request (nurse)**: sirf apni current-month row par; amount > 0;
  **ek hi PENDING advance at a time** → doosri request 409.
- **Mark paid**: `mode` (CASH/UPI/BANK) + `reference` (optional) store hota hai.

## Payslip

`GET /api/nurse/salary/{month}/payslip` — hamesha **apni** payslip (nurse own-only):
earnings (base/bonus), deductions (advance/deductions), net, attendance summary,
company header. PDF: reportlab.

## Related (same pattern, minimal)

`DoctorSalary`, `StaffSalary` — same fields + same formula; abhi sirf model layer
(routes Phase 5/6 mein).
