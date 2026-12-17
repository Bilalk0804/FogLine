import httpx
import pytest

from providers.visibility import OpenMeteoVisibilityProvider


def test_open_meteo_visibility_parses_nearest_hour():
    def handler(request: httpx.Request) -> httpx.Response:
        assert "visibility" in str(request.url)
        assert "latitude" in str(request.url)
        return httpx.Response(
            200,
            json={
                "hourly": {
                    "time": [
                        "2099-01-01T00:00",
                        "2099-01-01T01:00",
                        "2099-01-01T02:00",
                    ],
                    "visibility": [1200.0, 350.0, 800.0],
                }
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    provider = OpenMeteoVisibilityProvider(client=client)
    reading = provider.get_visibility("NDLS")
    assert reading.station_code == "NDLS"
    assert reading.latitude == pytest.approx(28.6415)
    assert reading.visibility_m in {1200.0, 350.0, 800.0}
    assert reading.observed_at is not None
    provider.close()


def test_unknown_station_raises():
    provider = OpenMeteoVisibilityProvider(
        client=httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200)))
    )
    with pytest.raises(KeyError):
        provider.get_visibility("NOPE")
    provider.close()
