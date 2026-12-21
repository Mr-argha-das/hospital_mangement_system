"""Dashboard data — greeting, KPIs (+deltas/sparks), attendance trend,
duty split, needs-attention, activity feed, quick actions.

HAR number real query se aata hai (koi fabricated data nahi). Stock metrics
(active nurses, pending approvals…) ka historical snapshot model mein nahi
hai — unke deltas "creation flow" (period vs previous period) hain; ye
report ke Open Questions mein documented hai.
"""
from datetime import date, datetime, timedelta

from mongoengine import Q

from app.core.permissions import has_permission
from app.models.audit import AdminAuditLog
from app.models.nurse import NurseAttendance, NurseDuty, NurseProfile
from app.models.ops import SOSAlert
from app.models.patient import PatientProfile
from app.models.user import Role, User
from app.services.attendance_service import get_on_duty_locations

RANGES = {"today": 1, "7": 7, "30": 30}


def parse_range(raw: str | None) -> dict:
    """?range=today|7|30 -> window metadata (default today)."""
    key = raw if raw in RANGES else "today"
    days = RANGES[key]
    now = datetime.utcnow()
    today0 = now.replace(hour=0, minute=0, second=0, microsecond=0)
    start = today0 - timedelta(days=days - 1)
    prev_start = start - timedelta(days=days)
    return {
        "key": key,
        "days": days,
        "hourly": days == 1,
        "start": start,
        "end": today0 + timedelta(days=1),   # exclusive
        "prev_start": prev_start,
        "prev_end": start,
        "today0": today0,
        "now": now,
    }


def greeting(name: str) -> str:
    hour = datetime.utcnow().hour
    part = "morning" if hour < 12 else ("afternoon" if hour < 17 else "evening")
    return f"Good {part}, {name}"


def relative_time(dt: datetime | None) -> str:
    if not dt:
        return ""
    secs = int((datetime.utcnow() - dt).total_seconds())
    if secs < 60:
        return "just now"
    if secs < 3600:
        return f"{secs // 60}m ago"
    if secs < 86400:
        return f"{secs // 3600}h ago"
    if secs < 86400 * 7:
        return f"{secs // 86400}d ago"
    return dt.strftime("%d %b %Y")


def _delta(cur: int, prev: int, good_up: bool) -> dict:
    """Arrow + colour: good_up=False (SOS/pending) me up = red."""
    diff = cur - prev
    if diff == 0:
        return {"dir": "flat", "text": "no change", "bad": False}
    return {
        "dir": "up" if diff > 0 else "down",
        "text": f"+{diff}" if diff > 0 else str(diff),
        "bad": not good_up,
    }


def _created_flow(model, start: datetime, end: datetime, field: str = "created_at") -> int:
    return model.objects(**{f"{field}__gte": start, f"{field}__lt": end}).count()


def _bucket_labels(rng: dict) -> list[str]:
    if rng["hourly"]:
        return [f"{h:02d}" for h in range(0, rng["now"].hour + 1)]
    labels = []
    d = rng["start"].date()
    while d < rng["end"].date():
        labels.append(d.strftime("%d %b"))
        d += timedelta(days=1)
    return labels


def _bucketize(timestamps: list[datetime], rng: dict) -> list[int]:
    """Timestamps -> per-hour (aaj) ya per-day counts, rng window ke andar."""
    labels = _bucket_labels(rng)
    out = [0] * len(labels)
    for ts in timestamps:
        if ts is None or ts < rng["start"] or ts >= rng["end"]:
            continue
        if rng["hourly"]:
            idx = ts.hour
        else:
            idx = (ts.date() - rng["start"].date()).days
        if 0 <= idx < len(out):
            out[idx] += 1
    return out


def kpi_cards(user, rng: dict, show_billing: bool) -> list[dict]:
    """4-7 KPI cards: value, delta (period vs prev period), spark, deep-link.
    Money KPI sirf show_billing=True par."""
    now, start = rng["now"], rng["start"]
    active_nurses = User.objects(role=Role.NURSE, is_active=True).count()
    present_today = NurseAttendance.objects(
        date=rng["today0"].date(), punch_in_at__ne=None
    ).count()
    open_sos = SOSAlert.objects(status="OPEN").count()
    pending = NurseProfile.objects(verification_status="PENDING").count()
    active_duties = NurseDuty.objects(
        is_active=True, duty_start__lte=now, duty_end__gte=now
    ).count()
    duty_patient_ids = [
        d.patient.id
        for d in NurseDuty.objects(is_active=True).only("patient")
        if d.patient is not None
    ]
    # A patient is closed either by the explicit lifecycle state or by an
    # elapsed service window. Use the same date boundary as the patient detail.
    today = date.today()
    closed_patients = PatientProfile.objects(
        Q(status="CLOSED") | Q(service_end__lte=today)
    ).count()

    # Under-care count excludes both explicitly closed cases and ended service
    # windows. Null/missing service_end means no scheduled end, so still active.
    patients_under_care = (
        PatientProfile.objects(
            Q(id__in=duty_patient_ids)
            & Q(status__ne="CLOSED")
            & (
                Q(service_end__gt=today)
                | Q(service_end__exists=False)
                | Q(service_end=None)
            )
        ).count()
        if duty_patient_ids else 0
    )

    def can(module: str) -> str:
        return f"/admin/{module}" if has_permission(user, module) else ""

    # --- flows (period vs previous period) for deltas + sparks -------------
    nurses_flow = list(
        User.objects(role=Role.NURSE, created_at__gte=rng["start"], created_at__lt=rng["end"])
        .only("created_at")
    )
    nurse_prev = User.objects(
        role=Role.NURSE, created_at__gte=rng["prev_start"], created_at__lt=rng["prev_start"] + (rng["end"] - rng["start"])
    ).count()
    duty_flow = list(
        NurseDuty.objects(created_at__gte=rng["start"], created_at__lt=rng["end"]).only("created_at")
    )
    duty_prev = NurseDuty.objects(
        created_at__gte=rng["prev_start"], created_at__lt=rng["start"]
    ).count()
    if rng["hourly"]:
        att_cur = present_today
        att_prev = NurseAttendance.objects(
            date=rng["today0"].date() - timedelta(days=1), punch_in_at__ne=None
        ).count()
        att_ts = [a.punch_in_at for a in NurseAttendance.objects(
            date=rng["today0"].date(), punch_in_at__ne=None
        ).only("punch_in_at")]
    else:
        att_cur = NurseAttendance.objects(
            punch_in_at__gte=rng["start"], punch_in_at__lt=rng["end"], punch_in_at__ne=None
        ).count()
        att_prev = NurseAttendance.objects(
            punch_in_at__gte=rng["prev_start"], punch_in_at__lt=rng["start"], punch_in_at__ne=None
        ).count()
        att_ts = [a.punch_in_at for a in NurseAttendance.objects(
            punch_in_at__gte=rng["start"], punch_in_at__lt=rng["end"], punch_in_at__ne=None
        ).only("punch_in_at")]
    sos_flow = SOSAlert.objects(created_at__gte=rng["start"], created_at__lt=rng["end"]).count()
    sos_prev = SOSAlert.objects(created_at__gte=rng["prev_start"], created_at__lt=rng["start"]).count()
    signups_flow = NurseProfile.objects(created_at__gte=rng["start"], created_at__lt=rng["end"]).count()
    signups_prev = NurseProfile.objects(created_at__gte=rng["prev_start"], created_at__lt=rng["start"]).count()
    duty_start_ts = [d.duty_start for d in NurseDuty.objects(
        duty_start__gte=rng["start"], duty_start__lt=rng["end"]
    ).only("duty_start")]
    duty_start_prev = NurseDuty.objects(
        duty_start__gte=rng["prev_start"], duty_start__lt=rng["start"]
    ).count()

    when = "today" if rng["hourly"] else f"in the last {rng['days']} days"

    cards = [
        {
            "key": "nurses", "label": "Active Nurses", "value": str(active_nurses),
            "icon": "users", "href": can("nurses"),
            "delta": _delta(len(nurses_flow), nurse_prev, good_up=True),
            "spark": _bucketize([u.created_at for u in nurses_flow], rng),
            "foot": f"{len(nurses_flow)} new {when}",
        },
        {
            "key": "patients", "label": "Patients under care", "value": str(patients_under_care),
            "icon": "bed", "href": can("patients"),
            "delta": _delta(len(duty_flow), duty_prev, good_up=True),
            "spark": _bucketize([d.created_at for d in duty_flow], rng),
            "foot": f"{len(duty_flow)} new duties {when}",
        },
        {
            "key": "closed_patients", "label": "Closed patients",
            "value": str(closed_patients), "icon": "folder-open",
            "href": can("patients"), "tone": "neutral",
            "delta": None, "spark": None,
            "foot": "closed status or service end date reached",
        },
        {
            "key": "attendance", "label": "Today's attendance",
            "value": str(present_today), "unit": f"/ {active_nurses}",
            "icon": "calendar-check", "href": can("attendance"),
            "delta": _delta(att_cur, att_prev, good_up=True),
            "spark": _bucketize(att_ts, rng),
            "foot": "present / active nurses",
        },
        {
            "key": "sos", "label": "Open SOS alerts", "value": str(open_sos),
            "icon": "siren", "tone": "danger", "href": can("sos"),
            "delta": _delta(sos_flow, sos_prev, good_up=False),
            "spark": _bucketize(
                [s.created_at for s in SOSAlert.objects(
                    created_at__gte=rng["start"], created_at__lt=rng["end"]
                ).only("created_at")], rng
            ),
            "foot": f"{sos_flow} opened {when}",
        },
        {
            "key": "pending", "label": "Pending approvals", "value": str(pending),
            "icon": "clipboard-list", "tone": "warning", "href": can("nurses") and "/admin/nurses/pending" or "",
            "delta": _delta(signups_flow, signups_prev, good_up=False),
            "spark": _bucketize(
                [p.created_at for p in NurseProfile.objects(
                    created_at__gte=rng["start"], created_at__lt=rng["end"]
                ).only("created_at")], rng
            ),
            "foot": f"{signups_flow} signups {when}",
        },
        {
            "key": "live", "label": "Live duties now", "value": str(active_duties),
            "icon": "activity", "href": can("attendance") and "/admin/attendance/live-map" or "",
            "delta": _delta(len(duty_start_ts), duty_start_prev, good_up=True),
            "spark": _bucketize(duty_start_ts, rng),
            "foot": "duty window open right now",
        },
    ]
    if show_billing:
        from app.models.money import PatientBill

        unpaid = PatientBill.objects(status="UNPAID").count()
        cards.append({
            "key": "billing", "label": "Unpaid bills", "value": str(unpaid),
            "icon": "receipt", "tone": "info", "href": can("billing"),
            "delta": None, "spark": None, "foot": "billing module enabled",
        })
    return cards


def attendance_series(rng: dict, active_nurses: int) -> dict:
    """Present vs absent (ya aaj hourly present) — real attendance records."""
    labels = _bucket_labels(rng)
    if rng["hourly"]:
        present = _bucketize(
            [a.punch_in_at for a in NurseAttendance.objects(
                date=rng["today0"].date(), punch_in_at__ne=None
            ).only("punch_in_at")], rng
        )
        return {"kind": "hourly", "labels": labels, "present": present, "absent": []}
    present = [0] * len(labels)
    for a in NurseAttendance.objects(
        date__gte=rng["start"].date(), date__lt=rng["end"].date(), punch_in_at__ne=None
    ).only("date"):
        idx = (a.date - rng["start"].date()).days
        if 0 <= idx < len(present):
            present[idx] += 1
    # absent = active roster me jinhone us din punch nahi kiya (current roster
    # based — historical roster snapshot model mein nahi, OQ report mein)
    absent = [max(active_nurses - p, 0) for p in present]
    return {"kind": "daily", "labels": labels, "present": present, "absent": absent}


def shift_split() -> dict:
    """Active duties grouped by shift — duty coverage donut."""
    counts = {"DAY": 0, "NIGHT": 0, "24_HOURS": 0, "Other": 0}
    for d in NurseDuty.objects(is_active=True).only("shift"):
        key = d.shift if d.shift in ("DAY", "NIGHT", "24_HOURS") else "Other"
        counts[key] += 1
    return {"labels": list(counts.keys()), "values": list(counts.values())}


def needs_attention(user, active_nurses: int, present_today: int) -> dict:
    """Open SOS (top) + approvals + unverified docs + not-punched-in.
    Har row ke paas real inline action (ack POST ya deep link)."""
    can_sos = has_permission(user, "sos")
    can_nurses = has_permission(user, "nurses")
    can_att = has_permission(user, "attendance")

    open_sos_total = SOSAlert.objects(status="OPEN").count() if can_sos else 0
    sos_rows = []
    if can_sos:
        for s in SOSAlert.objects(status="OPEN").order_by("-created_at").limit(5):
            sos_rows.append({
                "id": str(s.id),
                "who": s.user.name or s.user.phone,
                "message": (s.message or "")[:80],
                "time": relative_time(s.created_at),
                "ack": f"/admin/sos/{s.id}/acknowledge",
            })

    unverified = NurseProfile.objects(
        verification_status="APPROVED", police_verification_status__ne="VERIFIED"
    ).count()
    not_punched = max(active_nurses - present_today, 0)

    rows = []
    if can_sos:
        rows.append({
            "tone": "danger" if open_sos_total else "neutral",
            "icon": "siren",
            "title": f"{open_sos_total} open SOS" if open_sos_total else "No open SOS",
            "detail": "Highest priority — acknowledge or resolve.",
            "count": open_sos_total,
            "action_label": "Review", "action_url": "/admin/sos",
            "sos_rows": sos_rows,
        })
    if can_nurses:
        rows.append({
            "tone": "warning", "icon": "clipboard-list",
            "title": "Pending nurse approvals",
            "detail": "Self-registered nurses waiting for review.",
            "count": NurseProfile.objects(verification_status="PENDING").count(),
            "action_label": "Review", "action_url": "/admin/nurses/pending",
        })
        rows.append({
            "tone": "info", "icon": "badge-check",
            "title": "Unverified documents",
            "detail": "Approved nurses without verified police verification.",
            "count": unverified,
            "action_label": "Review", "action_url": "/admin/nurses",
        })
    if can_att:
        rows.append({
            "tone": "neutral", "icon": "clock",
            "title": "Nurses not punched in today",
            "detail": "Active nurses without a punch today.",
            "count": not_punched,
            "action_label": "Review", "action_url": "/admin/attendance",
        })
    return {"rows": rows}


def activity_feed() -> list[dict]:
    """Recent audit events — avatar initials + relative time (real rows)."""
    out = []
    for a in AdminAuditLog.objects().order_by("-created_at").limit(10):
        who = a.admin.name or a.admin.phone
        text = f"{who} · {a.action} · {a.module}"
        if a.summary:
            text += f" — {a.summary}"
        out.append({
            "initials": (who or "?")[:2],
            "text": text,
            "time": relative_time(a.created_at),
        })
    return out


def quick_actions(user) -> list[dict]:
    """Sab links existing pages par (koi dead button nahi)."""
    actions = []
    if has_permission(user, "nurses"):
        actions.append({"label": "Add nurse", "icon": "user-plus", "url": "/admin/nurses"})
        actions.append({"label": "Assign duty", "icon": "calendar-check", "url": "/admin/nurses"})
    if has_permission(user, "patients"):
        actions.append({"label": "Add patient", "icon": "bed", "url": "/admin/patients"})
    if has_permission(user, "notifications"):
        actions.append({"label": "Send notification", "icon": "send", "url": "/admin/notifications"})
    return actions


def live_map_payload(user) -> dict | None:
    """Checked-in nurses + last-seen (sirf attendance module wale admins)."""
    if not has_permission(user, "attendance"):
        return None
    data = get_on_duty_locations()
    pins = []
    for d in data["on_duty"]:
        pins.append({
            "name": d["nurse_name"] or d["phone"],
            "lat": d["location"]["lat"] if d["location"] else None,
            "lng": d["location"]["lng"] if d["location"] else None,
            "stale": d["stale"],
            "last_seen": relative_time(d["updated_at"]),
            "ward": d["ward"] or "",
        })
    return {"pins": pins, "count": data["count"]}
