"""Группа 3 — доставка: стоимость, час пик, расстояние, время (5 тестов)."""
from datetime import datetime, timedelta, timezone

import pytest

from app.services.geo import haversine_km, road_km
from app.services.pricing import PricingError, delivery_fee
from app.services import orders as svc

from .conftest import make_order, rest, user

UTC = timezone.utc


def at_local(h, m=0):
    """Время в Астане (UTC+5) → UTC."""
    return datetime(2026, 11, 19, h, m, tzinfo=timezone(timedelta(hours=5))).astimezone(UTC)


def test_fee_200_plus_47_per_km_rounded():
    assert delivery_fee(0, at_local(12)) == (200, False)
    assert delivery_fee(4.1, at_local(12)) == (390, False)   # 392,7 → 390
    assert delivery_fee(1.0, at_local(12)) == (250, False)   # 247 → 250


def test_peak_hours_18_to_21_are_1_5x():
    assert delivery_fee(4.1, at_local(18, 0)) == (590, True)
    assert delivery_fee(4.1, at_local(20, 59)) == (590, True)
    assert delivery_fee(4.1, at_local(17, 59))[1] is False
    assert delivery_fee(4.1, at_local(21, 0))[1] is False


def test_distance_is_straight_line_times_1_3(db):
    d = rest(db, "dastarkhan")
    home = (51.1010, 71.4176)
    straight = haversine_km(d.lat, d.lng, *home)
    assert road_km(d.lat, d.lng, *home) == pytest.approx(round(straight * 1.3, 1))
    assert road_km(d.lat, d.lng, *home) == 4.1


def test_negative_distance_is_error():
    with pytest.raises(PricingError):
        delivery_fee(-1, at_local(12))


def test_eta_after_accept(db):
    o = make_order(db)
    before = datetime.now(UTC)
    svc.restaurant_accept(db, o, user(db, "dastarkhan@foodflow.kz"), 35)
    ready = o.ready_eta.replace(tzinfo=UTC) if o.ready_eta.tzinfo is None else o.ready_eta
    eta = o.delivery_eta.replace(tzinfo=UTC) if o.delivery_eta.tzinfo is None else o.delivery_eta
    assert timedelta(minutes=34) < ready - before < timedelta(minutes=36)
    # 4,1 км × 3 мин + 5 мин на выдачу
    assert eta - ready == timedelta(minutes=4.1 * 3 + 5)
