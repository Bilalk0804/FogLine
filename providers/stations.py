"""Station code → lat/lon lookup for Open-Meteo visibility queries."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

_STATIONS_PATH = Path(__file__).with_name("stations.json")


@lru_cache(maxsize=1)
def load_stations() -> dict[str, dict[str, Any]]:
    with _STATIONS_PATH.open(encoding="utf-8") as f:
        raw = json.load(f)
    return {code.upper(): meta for code, meta in raw.items()}


def get_station(code: str) -> dict[str, Any]:
    stations = load_stations()
    key = code.strip().upper()
    if key not in stations:
        known = ", ".join(sorted(stations))
        raise KeyError(f"Unknown station code '{code}'. Known: {known}")
    return {"code": key, **stations[key]}


def resolve_route_stations(boarding: str, destination: str) -> list[dict[str, Any]]:
    """
    Return stations for a corridor segment including boarding and destination.

    Uses a fixed North-India corridor order so intermediate stops can be sampled
    for fog visibility along the route.
    """
    corridor = [
        "ASR",
        "LDH",
        "UMB",
        "PNP",
        "NDLS",
        "DLI",
        "GZB",
        "ALJN",
        "TDL",
        "ETW",
        "CNB",
        "LKO",
        "RBL",
        "PRYJ",
        "DDU",
        "BXR",
        "ARA",
        "PNBE",
    ]
    # Prefer PRYJ over ALD / DDU over MGS when both exist in mapping
    aliases = {"ALD": "PRYJ", "MGS": "DDU"}
    start = aliases.get(boarding.upper(), boarding.upper())
    end = aliases.get(destination.upper(), destination.upper())

    if start not in corridor or end not in corridor:
        return [get_station(boarding), get_station(destination)]

    i, j = corridor.index(start), corridor.index(end)
    if i <= j:
        segment = corridor[i : j + 1]
    else:
        segment = list(reversed(corridor[j : i + 1]))

    return [get_station(code) for code in segment]
