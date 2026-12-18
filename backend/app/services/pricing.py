"""Расчёт суммы заказа.

Доставка = 200 ₸ + 47 ₸ за км, с 18:00 до 21:00 — ×1,5, округление до 10 ₸.
Бесплатная доставка, если сумма блюд ≥ порога ресторана.
Промокод: процент (с потолком) или фиксированная сумма, минимальная сумма, лимит использований.
Блюда из стоп-листа и чужих ресторанов в заказ не попадают.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from ..config import (
    DELIVERY_BASE, DELIVERY_PER_KM, DELIVERY_ROUND_TO, PEAK_FROM_HOUR,
    PEAK_MULTIPLIER, PEAK_TO_HOUR,
)
from ..models import DiscountType, MenuItem, PromoCode, Restaurant
from .timeutil import local


class PricingError(ValueError):
    """Ошибка проверки корзины — отдаётся клиенту как 400/422."""


def _round_to(value: float, step: int) -> int:
    return int((value + step / 2) // step * step)


def is_peak(at: datetime) -> bool:
    h = local(at).hour
    return PEAK_FROM_HOUR <= h < PEAK_TO_HOUR


def delivery_fee(distance_km: float, at: datetime) -> tuple[int, bool]:
    """Стоимость доставки без учёта бесплатного порога. Возвращает (сумма, час пик?)."""
    if distance_km < 0:
        raise PricingError("Расстояние не может быть отрицательным")
    raw = DELIVERY_BASE + DELIVERY_PER_KM * distance_km
    peak = is_peak(at)
    if peak:
        raw *= PEAK_MULTIPLIER
    return _round_to(raw, DELIVERY_ROUND_TO), peak


def promo_discount(promo: PromoCode | None, items_total: int) -> int:
    if promo is None:
        return 0
    if not promo.is_active:
        raise PricingError(f"Промокод {promo.code} не действует")
    if promo.usage_limit is not None and promo.used_count >= promo.usage_limit:
        raise PricingError(f"Промокод {promo.code} уже использован максимальное число раз")
    if items_total < promo.min_order:
        raise PricingError(f"Промокод {promo.code} действует от {promo.min_order} ₸")
    if promo.discount_type == DiscountType.percent:
        d = items_total * promo.value // 100
    else:
        d = promo.value
    if promo.max_discount is not None:
        d = min(d, promo.max_discount)
    return min(d, items_total)


@dataclass
class QuoteLine:
    menu_item_id: int
    name: str
    price: int
    quantity: int

    @property
    def sum(self) -> int:
        return self.price * self.quantity


@dataclass
class Quote:
    lines: list[QuoteLine] = field(default_factory=list)
    items_total: int = 0
    discount: int = 0
    delivery_fee: int = 0
    delivery_fee_full: int = 0       # до применения бесплатной доставки
    free_delivery: bool = False
    is_peak: bool = False
    distance_km: float = 0.0
    total: int = 0
    promo_code: str | None = None

    def as_dict(self) -> dict:
        return {
            "lines": [
                {"menu_item_id": l.menu_item_id, "name": l.name, "price": l.price,
                 "quantity": l.quantity, "sum": l.sum}
                for l in self.lines
            ],
            "items_total": self.items_total,
            "discount": self.discount,
            "promo_code": self.promo_code,
            "distance_km": self.distance_km,
            "delivery_fee": self.delivery_fee,
            "delivery_fee_full": self.delivery_fee_full,
            "free_delivery": self.free_delivery,
            "is_peak": self.is_peak,
            "total": self.total,
        }


def build_quote(
    restaurant: Restaurant,
    items: list[tuple[MenuItem, int]],
    distance_km: float,
    at: datetime,
    promo: PromoCode | None = None,
) -> Quote:
    if not items:
        raise PricingError("Корзина пуста")
    q = Quote(distance_km=distance_km, promo_code=promo.code if promo else None)
    seen: dict[int, QuoteLine] = {}
    for item, qty in items:
        if qty <= 0:
            raise PricingError("Количество должно быть больше нуля")
        if qty > 50:
            raise PricingError("Слишком много порций одного блюда")
        if item.restaurant_id != restaurant.id:
            raise PricingError(f"«{item.name}» из другого ресторана")
        if not item.is_available:
            raise PricingError(f"«{item.name}» сейчас в стоп-листе")
        if item.id in seen:
            seen[item.id].quantity += qty
        else:
            seen[item.id] = QuoteLine(item.id, item.name, item.price, qty)
    q.lines = list(seen.values())
    q.items_total = sum(l.sum for l in q.lines)
    if q.items_total < restaurant.min_order:
        raise PricingError(f"Минимальная сумма заказа в «{restaurant.name}» — {restaurant.min_order} ₸")
    q.discount = promo_discount(promo, q.items_total)
    q.delivery_fee_full, q.is_peak = delivery_fee(distance_km, at)
    q.free_delivery = restaurant.free_delivery_from is not None and q.items_total >= restaurant.free_delivery_from
    q.delivery_fee = 0 if q.free_delivery else q.delivery_fee_full
    q.total = q.items_total - q.discount + q.delivery_fee
    return q
