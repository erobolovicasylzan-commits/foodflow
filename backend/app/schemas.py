"""Тела запросов (Pydantic)."""
from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field, field_validator

from .models import DiscountType, OrderStatus, PaymentMethod, RestaurantState


class LoginIn(BaseModel):
    email: str
    password: str


class RegisterIn(BaseModel):
    email: str = Field(min_length=5, max_length=120)
    password: str = Field(min_length=6, max_length=100)
    full_name: str = Field(min_length=2, max_length=120)
    phone: str | None = Field(default=None, max_length=32)

    @field_validator("email")
    @classmethod
    def _email(cls, v: str) -> str:
        v = v.strip().lower()
        if "@" not in v or "." not in v.split("@")[-1]:
            raise ValueError("Некорректный email")
        return v


class AddressIn(BaseModel):
    label: str = Field(min_length=1, max_length=40)
    street: str = Field(min_length=3, max_length=200)
    apartment: str | None = Field(default=None, max_length=40)
    entrance: str | None = Field(default=None, max_length=20)
    floor: str | None = Field(default=None, max_length=20)
    courier_comment: str | None = Field(default=None, max_length=300)
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)


class CartItemIn(BaseModel):
    menu_item_id: int
    quantity: int = Field(gt=0, le=50)


class QuoteIn(BaseModel):
    restaurant_id: int
    items: list[CartItemIn] = Field(min_length=1)
    address_id: int | None = None
    lat: float | None = None
    lng: float | None = None
    promo_code: str | None = None


class OrderIn(BaseModel):
    restaurant_id: int
    items: list[CartItemIn] = Field(min_length=1)
    address_id: int
    payment_method: PaymentMethod
    promo_code: str | None = None
    scheduled_for: datetime | None = None   # None — как можно скорее
    comment: str | None = Field(default=None, max_length=300)
    card_number: str | None = None          # если передать — заказ сразу оплачивается


class PayIn(BaseModel):
    card_number: str


class TransitionIn(BaseModel):
    to_status: OrderStatus
    cook_minutes: int | None = None
    reason: str | None = None


class AcceptIn(BaseModel):
    cook_minutes: int


class ReasonIn(BaseModel):
    reason: str | None = Field(default=None, max_length=200)


class MenuItemPatch(BaseModel):
    is_available: bool | None = None
    price: int | None = Field(default=None, gt=0)
    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=300)


class MenuItemCreate(BaseModel):
    category_id: int | None = None
    name: str = Field(min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=300)
    price: int = Field(gt=0)
    weight_g: int | None = Field(default=None, gt=0)


class ShiftIn(BaseModel):
    on: bool


class LocationIn(BaseModel):
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)


class RestaurantStatePatch(BaseModel):
    state: RestaurantState


class PromoIn(BaseModel):
    code: str = Field(min_length=2, max_length=40)
    description: str | None = None
    discount_type: DiscountType
    value: int = Field(gt=0)
    max_discount: int | None = Field(default=None, gt=0)
    min_order: int = Field(default=0, ge=0)
    usage_limit: int | None = Field(default=None, gt=0)
    is_active: bool = True

    @field_validator("code")
    @classmethod
    def _upper(cls, v: str) -> str:
        return v.strip().upper()


class PromoPatch(BaseModel):
    is_active: bool | None = None
    description: str | None = None
    value: int | None = Field(default=None, gt=0)
    max_discount: int | None = None
    min_order: int | None = Field(default=None, ge=0)
    usage_limit: int | None = None


class ReviewIn(BaseModel):
    restaurant_rating: int = Field(ge=1, le=5)
    courier_rating: int | None = Field(default=None, ge=1, le=5)
    comment: str | None = Field(default=None, max_length=500)
