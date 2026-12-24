"""Dashboard patient KPIs use the patient lifecycle and service-window rules."""
from datetime import date, datetime, timedelta

from app.models.patient import PatientProfile
from app.models.user import Role, User
from app.services.panel_dashboard_service import kpi_cards, parse_range


def _patient(make_user, phone: str, status: str = "OPEN", end=None):
    user = make_user(Role.PATIENT, phone, name=f"Patient {phone}")
    profile = PatientProfile(
        user=user, name=user.name, status=status, service_end=end,
    ).save()
    return profile


def test_closed_patient_kpi_matches_explicit_patient_list_status(
    make_user, make_duty,
):
    today = date.today()
    admin = User.objects(role=Role.ADMIN).first()
    nurse = make_user(Role.NURSE, "9899000001", name="Dashboard nurse")

    explicitly_closed = _patient(make_user, "9899000002", status="CLOSED")
    archived_closed = _patient(make_user, "9899000011", status="CLOSED")
    archived_closed.is_archived = True
    archived_closed.save()
    ended_yesterday = _patient(
        make_user, "9899000003", end=today - timedelta(days=1),
    )
    ends_today = _patient(make_user, "9899000004", end=today)
    ends_tomorrow = _patient(
        make_user, "9899000005", end=today + timedelta(days=1),
    )
    blocked_but_ended = _patient(
        make_user, "9899000006", status="BLOCKED", end=today - timedelta(days=1),
    )
    legacy_missing_status = _patient(
        make_user, "9899000007", end=today - timedelta(days=1),
    )
    no_end_date = _patient(make_user, "9899000008")
    active_without_nurse_duty = _patient(
        make_user, "9899000009", end=today + timedelta(days=5),
    )
    blocked_but_future = _patient(
        make_user, "9899000010", status="BLOCKED", end=today + timedelta(days=5),
    )
    # Simulate an imported legacy row where the lifecycle field was never stored.
    PatientProfile._get_collection().update_one(
        {"_id": legacy_missing_status.id}, {"$unset": {"status": ""}},
    )

    # A nurse assignment is intentionally not required for an OPEN patient to
    # count as under care. Expired, CLOSED, and BLOCKED records stay excluded.
    make_duty(nurse, ended_yesterday)
    make_duty(nurse, ends_tomorrow)
    make_duty(nurse, explicitly_closed)

    cards = kpi_cards(admin, parse_range("today"), False)
    values = {card["key"]: card["value"] for card in cards}
    labels = {card["label"] for card in cards}

    assert "Closed patients" in labels
    patient_card = next(card for card in cards if card["key"] == "patients")
    assert patient_card["label"] == "Active patient"
    assert patient_card["href"] == "/admin/patients?status=OPEN"
    assert values["closed_patients"] == "1"
    assert values["patients"] == "3"  # future dates + no end date, with or without duty
    assert ends_today.service_end == today
    assert no_end_date.service_end is None
    assert active_without_nurse_duty.status == "OPEN"
    assert blocked_but_future.status == "BLOCKED"
