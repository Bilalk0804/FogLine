from datetime import date
from unittest.mock import MagicMock

from agent.decision import AgentDecision
from agent.runner import rule_based_decision
from app.models import StationVisibilityReading, StatusSnapshot, Trip
from app.repo import reset_local_repository
from providers.visibility import StationVisibility


def _trip(**kwargs):
    base = dict(
        trip_id="t1",
        owner_id="user-1",
        train_number="12301",
        journey_date=date(2026, 12, 20),
        boarding_station="NDLS",
        destination_station="CNB",
        family_contact={"name": "Amina", "email": "amina@example.com"},
        status="active",
        created_at="2026-12-17T10:00:00+00:00",
        updated_at="2026-12-17T10:00:00+00:00",
        last_notified_eta=None,
    )
    base.update(kwargs)
    return Trip.model_validate(base)


def _snap(delay=10, vis=400.0):
    return StatusSnapshot(
        snapshot_id="s1",
        trip_id="t1",
        recorded_at="2026-12-17T10:00:00+00:00",
        train_delay_min=delay,
        estimated_delay_min=delay,
        current_station="NDLS",
        train_status="test",
        visibility_by_station=[
            StationVisibilityReading(
                station_code="NDLS",
                name="New Delhi",
                visibility_m=vis,
            )
        ],
        poll_index=0,
    )


def test_rule_based_decision_first_notify():
    trip = _trip()
    snap = _snap(delay=10, vis=150)
    decision = rule_based_decision(trip, snap, [snap])
    assert decision.estimated_delay_min >= 10
    assert decision.should_notify is True
    assert decision.leave_for_station_at
    assert "delay" in decision.message_to_family.lower() or "Delay" in decision.message_to_family


def test_rule_based_no_spam_under_30():
    trip = _trip(last_notified_eta=40)
    snap = _snap(delay=50, vis=2000)
    decision = rule_based_decision(trip, snap, [snap])
    assert decision.should_notify is False


def test_poller_uses_mocked_agent(client, auth_headers, monkeypatch):
    monkeypatch.setenv("USE_LOCAL_STORE", "1")
    monkeypatch.setenv("MOCK_SCENARIO", "worsening")
    monkeypatch.setenv("FOGLINE_DISABLE_BEDROCK", "1")
    reset_local_repository()

    created = client.post(
        "/trips",
        json={
            "train_number": "12301",
            "journey_date": date.today().isoformat(),
            "boarding_station": "NDLS",
            "destination_station": "CNB",
            "family_contact": {"name": "Amina", "email": "amina@example.com"},
        },
        headers=auth_headers,
    )
    assert created.status_code == 201
    trip_id = created.json()["trip_id"]

    def fake_route(self, boarding, destination):
        return [
            StationVisibility(
                station_code="NDLS",
                name="New Delhi",
                latitude=28.64,
                longitude=77.22,
                visibility_m=400.0,
                observed_at="2026-12-17T06:00",
            ),
            StationVisibility(
                station_code="CNB",
                name="Kanpur Central",
                latitude=26.45,
                longitude=80.33,
                visibility_m=300.0,
                observed_at="2026-12-17T06:00",
            ),
        ]

    monkeypatch.setattr(
        "providers.visibility.OpenMeteoVisibilityProvider.get_route_visibility",
        fake_route,
    )

    fake_decision = AgentDecision(
        estimated_delay_min=55,
        leave_for_station_at="2026-12-20T08:10:00+05:30",
        confidence=0.8,
        should_notify=True,
        message_to_family="Family: delay about 55 min",
        message_to_traveller="Leave around 08:10",
    )
    mock_run = MagicMock(return_value=(fake_decision, "bedrock"))
    monkeypatch.setattr("poller.handler.run_trip_agent", mock_run)

    published = []

    def fake_publish(subject, message):
        published.append((subject, message))
        return {"status": "skipped"}

    monkeypatch.setattr("poller.handler.publish_family_alert", fake_publish)

    poll = client.post("/dev/poll")
    assert poll.status_code == 200, poll.text
    assert poll.json()["results"][0]["estimated_delay_min"] == 55
    assert poll.json()["results"][0]["notified"] is True
    assert mock_run.called
    assert published

    fetched = client.get(f"/trips/{trip_id}", headers=auth_headers).json()
    assert fetched["trip"]["last_notified_eta"] == 55
    assert fetched["trip"]["leave_for_station_at"] == "2026-12-20T08:10:00+05:30"
    assert "55" in (fetched["trip"]["last_message_to_family"] or "")

    # Second poll with small ETA change should not notify again
    fake_decision2 = fake_decision.model_copy(update={"estimated_delay_min": 60})
    mock_run.return_value = (fake_decision2, "bedrock")
    published.clear()
    poll2 = client.post("/dev/poll")
    assert poll2.status_code == 200
    assert poll2.json()["results"][0]["notified"] is False
    assert published == []


def test_dev_poll_forbidden_without_local_store(client, monkeypatch):
    monkeypatch.setenv("USE_LOCAL_STORE", "0")
    res = client.post("/dev/poll")
    assert res.status_code == 403
