"""Группа 2 — сумма заказа (8 тестов)."""
from datetime import datetime, timezone

import pytest

from app.models import DiscountType, MenuItem, PromoCode, Restaurant
from app.services.pricing import PricingError, build_quote

NOON = datetime(2026, 11, 19, 7, 0, tzinfo=timezone.utc)   # 12:00 в Астане — не час пик


def rest(**kw):
    d = dict(id=1, name="Дастархан", min_order=2500, free_delivery_from=5000)
    d.update(kw)
    return Restaurant(**d)


def dish(id, name, price, rid=1, available=True):
    return MenuItem(id=id, restaurant_id=rid, name=name, price=price, is_available=available)


BESH = dish(1, "Бешбармак", 3200)
TEA = dish(2, "Чай с молоком", 140)
KAZY = dish(3, "Казы", 2900, available=False)
STUDENT10 = PromoCode(code="STUDENT10", discount_type=DiscountType.percent, value=10, max_discount=1000,
                      min_order=2000, usage_limit=500, used_count=0, is_active=True)


def test_slide_example_total_3522():
    q = build_quote(rest(), [(BESH, 1), (TEA, 2)], 4.1, NOON, STUDENT10)
    assert (q.items_total, q.discount, q.delivery_fee, q.total) == (3480, 348, 390, 3522)


def test_percent_promo_is_capped():
    big = dish(4, "Сет", 15000)
    q = build_quote(rest(), [(big, 1)], 2.0, NOON, STUDENT10)
    assert q.discount == 1000


def test_fixed_promo_and_its_min_order():
    w = PromoCode(code="WELCOME500", discount_type=DiscountType.fixed, value=500, min_order=3000,
                  used_count=0, is_active=True)
    assert build_quote(rest(), [(BESH, 1)], 1.0, NOON, w).discount == 500
    with pytest.raises(PricingError, match="от 3000"):
        build_quote(rest(min_order=0), [(TEA, 2)], 1.0, NOON, w)


def test_inactive_and_exhausted_promo():
    off = PromoCode(code="NIGHT15", discount_type=DiscountType.percent, value=15, min_order=0,
                    used_count=0, is_active=False)
    with pytest.raises(PricingError, match="не действует"):
        build_quote(rest(), [(BESH, 1)], 1.0, NOON, off)
    used = PromoCode(code="X", discount_type=DiscountType.fixed, value=100, min_order=0,
                     usage_limit=3, used_count=3, is_active=True)
    with pytest.raises(PricingError, match="максимальное"):
        build_quote(rest(), [(BESH, 1)], 1.0, NOON, used)


def test_stop_list_item_cannot_be_ordered():
    with pytest.raises(PricingError, match="стоп-листе"):
        build_quote(rest(), [(BESH, 1), (KAZY, 1)], 1.0, NOON)


def test_restaurant_min_order():
    with pytest.raises(PricingError, match="Минимальная сумма"):
        build_quote(rest(), [(TEA, 3)], 1.0, NOON)


def test_free_delivery_from_threshold():
    q = build_quote(rest(), [(BESH, 2)], 4.1, NOON)
    assert q.items_total == 6400 and q.free_delivery and q.delivery_fee == 0
    assert q.delivery_fee_full == 390 and q.total == 6400


def test_foreign_item_rejected_and_duplicates_merged():
    alien = dish(9, "Чизбургер", 2800, rid=5)
    with pytest.raises(PricingError, match="другого ресторана"):
        build_quote(rest(), [(BESH, 1), (alien, 1)], 1.0, NOON)
    q = build_quote(rest(), [(BESH, 1), (TEA, 1), (TEA, 1)], 1.0, NOON)
    assert [(l.name, l.quantity) for l in q.lines] == [("Бешбармак", 1), ("Чай с молоком", 2)]
