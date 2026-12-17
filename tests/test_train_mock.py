import os
from datetime import date

from providers.train_status import MockTrainStatusProvider, estimate_delay_minutes


def test_worsening_builds_delay(monkeypatch):
    monkeypatch.setenv("MOCK_SCENARIO", "worsening")
    provider = MockTrainStatusProvider()
    d0 = provider.get_status("12301", date.today(), "NDLS", "PNBE", poll_index=0)
    d2 = provider.get_status("12301", date.today(), "NDLS", "PNBE", poll_index=2)
    assert d0.delay_min < d2.delay_min
    assert d0.scenario == "worsening"


def test_on_time_zero_delay(monkeypatch):
    monkeypatch.setenv("MOCK_SCENARIO", "on_time")
    provider = MockTrainStatusProvider()
    status = provider.get_status("12301", date.today(), "NDLS", "CNB", poll_index=5)
    assert status.delay_min == 0


def test_estimate_delay_adds_fog_padding():
    base = 20
    estimated = estimate_delay_minutes(
        base,
        [
            {"station_code": "NDLS", "visibility_m": 150},
            {"station_code": "CNB", "visibility_m": 2000},
        ],
    )
    assert estimated == base + 45
