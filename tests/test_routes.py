from datetime import date

from app.security import decrypt_text, encrypt_text


def test_health(client):
    res = client.get("/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"
    assert body["service"] == "fogline"
    assert body["auth"] == "jwt"


def test_trips_require_auth(client):
    res = client.post(
        "/trips",
        json={
            "train_number": "12301",
            "journey_date": date.today().isoformat(),
            "boarding_station": "NDLS",
            "destination_station": "PNBE",
            "family_contact": {"name": "Amina", "email": "amina@example.com"},
        },
    )
    assert res.status_code == 401


def test_create_and_get_trip(client, auth_headers):
    payload = {
        "train_number": "12301",
        "journey_date": date.today().isoformat(),
        "boarding_station": "ndls",
        "destination_station": "PNBE",
        "family_contact": {
            "name": "Amina",
            "email": "amina@example.com",
        },
    }
    created = client.post("/trips", json=payload, headers=auth_headers)
    assert created.status_code == 201, created.text
    trip = created.json()
    assert trip["boarding_station"] == "NDLS"
    assert trip["status"] == "active"
    assert trip["owner_id"]
    trip_id = trip["trip_id"]

    fetched = client.get(f"/trips/{trip_id}", headers=auth_headers)
    assert fetched.status_code == 200
    body = fetched.json()
    assert body["trip"]["trip_id"] == trip_id
    assert body["trip"]["family_contact"]["email"] == "amina@example.com"
    assert body["latest_status"] is None


def test_create_trip_unknown_station(client, auth_headers):
    payload = {
        "train_number": "12301",
        "journey_date": date.today().isoformat(),
        "boarding_station": "ZZZZ",
        "destination_station": "PNBE",
        "family_contact": {"name": "Amina", "phone": "+910000000000"},
    }
    res = client.post("/trips", json=payload, headers=auth_headers)
    assert res.status_code == 400


def test_get_missing_trip(client, auth_headers):
    res = client.get("/trips/does-not-exist", headers=auth_headers)
    assert res.status_code == 404


def test_forbidden_other_user_trip(client, auth_headers):
    created = client.post(
        "/trips",
        json={
            "train_number": "12301",
            "journey_date": date.today().isoformat(),
            "boarding_station": "NDLS",
            "destination_station": "PNBE",
            "family_contact": {"name": "Amina", "email": "amina@example.com"},
        },
        headers=auth_headers,
    )
    trip_id = created.json()["trip_id"]

    other = client.post(
        "/auth/register",
        json={"email": "other@example.com", "password": "password123"},
    )
    other_headers = {"Authorization": f"Bearer {other.json()['access_token']}"}
    res = client.get(f"/trips/{trip_id}", headers=other_headers)
    assert res.status_code == 403


def test_fernet_round_trip():
    token = encrypt_text("family@example.com")
    assert token != "family@example.com"
    assert decrypt_text(token) == "family@example.com"


def test_poll_now_requires_auth(client):
    res = client.post("/poll")
    assert res.status_code == 401


def test_poll_now_writes_snapshot(client, auth_headers, monkeypatch):
    monkeypatch.setenv("MOCK_SCENARIO", "worsening")
    monkeypatch.setenv("USE_LOCAL_STORE", "1")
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
    trip_id = created.json()["trip_id"]

    from providers.visibility import StationVisibility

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

    poll = client.post("/poll", headers=auth_headers)
    assert poll.status_code == 200, poll.text
    assert poll.json()["processed"] == 1

    fetched = client.get(f"/trips/{trip_id}", headers=auth_headers).json()
    assert fetched["latest_status"] is not None


def test_dev_poll_writes_snapshot(client, auth_headers, monkeypatch):
    monkeypatch.setenv("MOCK_SCENARIO", "worsening")
    monkeypatch.setenv("USE_LOCAL_STORE", "1")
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
    trip_id = created.json()["trip_id"]

    from providers.visibility import StationVisibility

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

    poll1 = client.post("/dev/poll")
    assert poll1.status_code == 200, poll1.text
    assert poll1.json()["processed"] == 1

    poll2 = client.post("/dev/poll")
    assert poll2.status_code == 200
    d1 = poll1.json()["results"][0]["train_delay_min"]
    d2 = poll2.json()["results"][0]["train_delay_min"]
    assert d2 > d1

    fetched = client.get(f"/trips/{trip_id}", headers=auth_headers).json()
    latest = fetched["latest_status"]
    assert latest is not None
    assert latest["visibility_by_station"]
    assert "estimated_delay_min" in latest
