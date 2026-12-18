"""Расстояния. Платный API карт не используется: по прямой × 1,3 (коэффициент дорог)."""
from __future__ import annotations

import math

from ..config import ROAD_FACTOR

EARTH_RADIUS_KM = 6371.0


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(math.sqrt(a))


def road_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Расстояние «по дорогам», округлённое до 0,1 км."""
    return round(haversine_km(lat1, lng1, lat2, lng2) * ROAD_FACTOR, 1)
