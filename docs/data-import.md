# Data Import (Admin Panel) — Excel bulk import

> ⚠ **PII WARNING:** source workbook mein personal data hai (Aadhaar, bank
> details, patient health records). Workbook ko **encrypted rakhein**, kisi ke
> saath share **na karein**, aur import ke baad email/chat se **delete** kar
> dein. Yeh file sirf upload ke dauran server par rehti hai — batch khatam
> hote hi delete ho jaati hai.

## Kya import hota hai

| Group | Sheets | Default |
|---|---|---|
| Core | user (NURSE/PATIENT/DOCTOR), nurse/patient/doctor profile, hospital, equipment, lead, duty, attendance, visit, consent, salary, vitals, notes, medication | ticked |
| Billing | patient_bill, all_payments_history, user_joining_fees | sirf tab jab `ADMIN_SHOW_BILLING` **aur** `ADMIN_SHOW_PAYMENTS` dono true hon; warna "Skipped: billing/payments module is disabled" |
| Optional | site_settings, notification | unticked |
| Never | pending_otp, nurse_face_profiles, nurse_live_location, s_o_s_alert, README/summary | hamesha skip |
| No model (OQ) | user_equipment_request, patient_invoice, about_us | flagged, import nahi |

- **ADMIN users kabhi nahi import** (Admin Management page se bante hain).
- Imported users ka **password nahi** hota — login **phone + OTP** se;
  `token_version=0`, `password_hash=None`.
- **Closed patients**: `service_end <= aaj` ⇒ `status=CLOSED` (derived —
  duplicate flag nahi). Default **include ON**; switch OFF par closed patient
  + unke dependants skip (report mein count). Original
  `service_start/service_end` DB mein store hote hain.
- Patients list ke **Open/Closed/Blocked tabs** par imported patients dikhte
  hain; closed patients **assign-duty picker** aur **"Patients under care" KPI**
  mein nahi aate.

## Flow (5 steps)

1. **Upload** — sirf `.xlsx` (`.xlsm` reject), max 20 MB, zip-bomb guards,
   openpyxl `read_only + data_only` (formulas kabhi evaluate nahi).
2. **Detect** — sheet name + headers se entity match; missing/unexpected
   columns report; unknown sheets "Ignored".
3. **Preview (dry run — kuch write nahi)** — per-sheet Create/Merge/Skip/
   Error/Warning counts, row table (filters: all/create/warnings/errors),
   CSV error report. Sensitive fields **masked** (last 4).
4. **Confirm** — "I have taken a backup" tick + type `IMPORT` + sheet
   selection + include-closed switch. Single-import lock (ek saath ek hi
   batch).
5. **Run & report** — background task, chunks of 200, progress poll (2s),
   summary + CSV report (7 din baad delete). **Rollback** sirf batch-created
   docs delete karta hai (reverse dependency order); live dependants ho to
   refused with explanation.

## Idempotency

- Har doc par `legacy_id` (workbook `_id`) + `import_batch_id` (indexed).
- Re-upload: `legacy_id` mila to **skip — 0 duplicates**.
- References in-memory `legacy_id -> ObjectId` map se rewrite hote hain
  (dependency order: hospital → equipment → user → profiles → duties → baaki).
- Existing user with same phone: **MERGE** — overwrite nahi, sirf blanks
  fill; `legacy_id` link hota hai; rollback merged ko kabhi delete nahi karta.

## Endpoints

```
GET  /admin/import                     history + upload
POST /admin/import/upload              file save (private) -> preview
GET  /admin/import/preview?id=         detect + dry run + confirm
POST /admin/import/{id}/start          backup tick + IMPORT confirm -> run
GET  /admin/import/{id}               report page (poll karta hai)
GET  /admin/import/{id}/progress       JSON progress
GET  /admin/import/{id}/report.csv     full report (creator/super-admin)
POST /admin/import/{id}/rollback       batch-created docs delete
GET  /admin/import/template/{kind}.xlsx  nurses|patients|doctors|leads
```

Permission module: **`imports`** (super-admin default; restricted admin ko
explicit chahiye). Har step `AdminAuditLog` mein — sirf file hash + counts
(row data / phone / Aadhaar kabhi nahi). CSRF sab POST par.

## Tests

```bash
cd backend && .venv/bin/python -m pytest tests/test_data_import.py -q
```

Fixture workbook har quirk reproduce karta hai: duplicate phones, 9/12-digit
aur glued numbers, blank names, dangling refs, closed/end anomalies, lead
`/` numbers, test data, never-sheets.

## NOT verified (real file)

- Real `HMS_Master_Audit_Workbook_FULL_DATA.xlsx` par **acceptance run nahi
  hua** (file workspace mein nahi thi). Acceptance: 114 patients (41 closed
  / 73 active switch-ON), 23 nurses, 2 doctors, 4 admins skipped, 236 leads
  + exact warning/error counts.
- `nurse_profile.qualification/experience` aur `user_equipment_request`,
  `patient_invoice`, `about_us` ke liye **model nahi** (Open Questions).
