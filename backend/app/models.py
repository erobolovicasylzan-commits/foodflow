"""12 таблиц FoodFlow.

users, addresses, restaurants, categories, menu_items, promo_codes,
orders, order_items, order_status_history, couriers, payments, reviews
"""
from __future__ import annotations

import enum
from datetime import datetime, timezone

from sqlalchemy import (
    Boolean, CheckConstraint, DateTime, Enum, Float, ForeignKey, Integer,
    String, Text, UniqueConstraint, Index,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _enum(cls):
    # Храним значения (строки), а не имена — так читается в SQL-запросах
    return Enum(cls, native_enum=False, length=32, values_callable=lambda e: [m.value for m in e])


class Role(str, enum.Enum):
    customer = "customer"
    restaurant = "restaurant"
    courier = "courier"
    admin = "admin"
    system = "system"   # только для истории статусов


class OrderStatus(str, enum.Enum):
    created = "created"
    paid = "paid"
    accepted = "accepted"
    cooking = "cooking"
    ready = "ready"
    courier_assigned = "courier_assigned"
    picked_up = "picked_up"
    delivered = "delivered"
    cancelled = "cancelled"


class RestaurantState(str, enum.Enum):
    open = "open"        # принимает заказы (в рабочие часы)
    paused = "paused"    # приём на паузе
    closed = "closed"    # закрыт администратором


class PaymentMethod(str, enum.Enum):
    card = "card"
    cash = "cash"


class PaymentStatus(str, enum.Enum):
    pending = "pending"
    succeeded = "succeeded"
    failed = "failed"
    refunded = "refunded"


class DiscountType(str, enum.Enum):
    percent = "percent"
    fixed = "fixed"


class TransitionResult(str, enum.Enum):
    ok = "ok"
    rejected = "rejected"


# 1 -------------------------------------------------------------------------
class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(120), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    full_name: Mapped[str] = mapped_column(String(120))
    phone: Mapped[str | None] = mapped_column(String(32))
    role: Mapped[Role] = mapped_column(_enum(Role), index=True)
    # Для партнёра — ресторан, которым он управляет
    restaurant_id: Mapped[int | None] = mapped_column(ForeignKey("restaurants.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    addresses: Mapped[list[Address]] = relationship(back_populates="user", cascade="all, delete-orphan")
    courier: Mapped[Courier | None] = relationship(back_populates="user", uselist=False)


# 2 -------------------------------------------------------------------------
class Address(Base):
    __tablename__ = "addresses"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    label: Mapped[str] = mapped_column(String(40))            # «Дом», «Работа»
    street: Mapped[str] = mapped_column(String(200))          # пр. Кабанбай батыра, 53
    apartment: Mapped[str | None] = mapped_column(String(40))
    entrance: Mapped[str | None] = mapped_column(String(20))
    floor: Mapped[str | None] = mapped_column(String(20))
    courier_comment: Mapped[str | None] = mapped_column(String(300))
    lat: Mapped[float] = mapped_column(Float)
    lng: Mapped[float] = mapped_column(Float)

    user: Mapped[User] = relationship(back_populates="addresses")


# 3 -------------------------------------------------------------------------
class Restaurant(Base):
    __tablename__ = "restaurants"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True)
    slug: Mapped[str] = mapped_column(String(60), unique=True)
    cuisine: Mapped[str] = mapped_column(String(40), index=True)
    description: Mapped[str | None] = mapped_column(Text)
    address: Mapped[str] = mapped_column(String(200))
    lat: Mapped[float] = mapped_column(Float)
    lng: Mapped[float] = mapped_column(Float)
    rating: Mapped[float] = mapped_column(Float, default=4.5)
    avg_cook_min: Mapped[int] = mapped_column(Integer, default=25)
    min_order: Mapped[int] = mapped_column(Integer, default=2000)
    free_delivery_from: Mapped[int | None] = mapped_column(Integer)  # бесплатно от N ₸
    opens_at: Mapped[int] = mapped_column(Integer, default=10)       # час, местное время
    closes_at: Mapped[int] = mapped_column(Integer, default=23)
    state: Mapped[RestaurantState] = mapped_column(_enum(RestaurantState), default=RestaurantState.open)
    color: Mapped[str] = mapped_column(String(16), default="#c2602f")  # цвет карточки

    categories: Mapped[list[Category]] = relationship(
        back_populates="restaurant", cascade="all, delete-orphan", order_by="Category.position"
    )
    items: Mapped[list[MenuItem]] = relationship(back_populates="restaurant", cascade="all, delete-orphan")


# 4 -------------------------------------------------------------------------
class Category(Base):
    __tablename__ = "categories"

    id: Mapped[int] = mapped_column(primary_key=True)
    restaurant_id: Mapped[int] = mapped_column(ForeignKey("restaurants.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(80))
    position: Mapped[int] = mapped_column(Integer, default=0)

    restaurant: Mapped[Restaurant] = relationship(back_populates="categories")
    items: Mapped[list[MenuItem]] = relationship(back_populates="category")


# 5 -------------------------------------------------------------------------
class MenuItem(Base):
    __tablename__ = "menu_items"
    __table_args__ = (CheckConstraint("price > 0", name="ck_menu_price_positive"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    restaurant_id: Mapped[int] = mapped_column(ForeignKey("restaurants.id", ondelete="CASCADE"), index=True)
    category_id: Mapped[int | None] = mapped_column(ForeignKey("categories.id", ondelete="SET NULL"))
    name: Mapped[str] = mapped_column(String(120), index=True)
    description: Mapped[str | None] = mapped_column(String(300))
    price: Mapped[int] = mapped_column(Integer)                 # ₸, целые
    weight_g: Mapped[int | None] = mapped_column(Integer)
    is_available: Mapped[bool] = mapped_column(Boolean, default=True)  # False = в стоп-листе

    restaurant: Mapped[Restaurant] = relationship(back_populates="items")
    category: Mapped[Category | None] = relationship(back_populates="items")


# 6 -------------------------------------------------------------------------
class PromoCode(Base):
    __tablename__ = "promo_codes"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    description: Mapped[str | None] = mapped_column(String(200))
    discount_type: Mapped[DiscountType] = mapped_column(_enum(DiscountType))
    value: Mapped[int] = mapped_column(Integer)                  # % или ₸
    max_discount: Mapped[int | None] = mapped_column(Integer)    # потолок скидки, ₸
    min_order: Mapped[int] = mapped_column(Integer, default=0)
    usage_limit: Mapped[int | None] = mapped_column(Integer)     # всего использований
    used_count: Mapped[int] = mapped_column(Integer, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


# 7 -------------------------------------------------------------------------
class Order(Base):
    __tablename__ = "orders"
    __table_args__ = (Index("ix_orders_status_created", "status", "created_at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    customer_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    restaurant_id: Mapped[int] = mapped_column(ForeignKey("restaurants.id"), index=True)
    courier_id: Mapped[int | None] = mapped_column(ForeignKey("couriers.id"), index=True)
    promo_code_id: Mapped[int | None] = mapped_column(ForeignKey("promo_codes.id"))
    status: Mapped[OrderStatus] = mapped_column(_enum(OrderStatus), default=OrderStatus.created, index=True)

    # Снимок адреса: клиент может удалить адрес, заказ должен остаться
    address_text: Mapped[str] = mapped_column(String(300))
    address_lat: Mapped[float] = mapped_column(Float)
    address_lng: Mapped[float] = mapped_column(Float)
    courier_comment: Mapped[str | None] = mapped_column(String(300))
    customer_comment: Mapped[str | None] = mapped_column(String(300))  # для ресторана

    distance_km: Mapped[float] = mapped_column(Float)
    items_total: Mapped[int] = mapped_column(Integer)
    discount: Mapped[int] = mapped_column(Integer, default=0)
    delivery_fee: Mapped[int] = mapped_column(Integer)
    total: Mapped[int] = mapped_column(Integer)
    is_peak: Mapped[bool] = mapped_column(Boolean, default=False)
    payment_method: Mapped[PaymentMethod] = mapped_column(_enum(PaymentMethod))

    scheduled_for: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # None = как можно скорее
    cook_minutes: Mapped[int | None] = mapped_column(Integer)
    ready_eta: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    delivery_eta: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    accept_deadline: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    courier_score: Mapped[float | None] = mapped_column(Float)
    courier_earning: Mapped[int | None] = mapped_column(Integer)
    cancel_reason: Mapped[str | None] = mapped_column(String(200))

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    customer: Mapped[User] = relationship(foreign_keys=[customer_id])
    restaurant: Mapped[Restaurant] = relationship()
    courier: Mapped[Courier | None] = relationship(back_populates="orders")
    promo_code: Mapped[PromoCode | None] = relationship()
    items: Mapped[list[OrderItem]] = relationship(back_populates="order", cascade="all, delete-orphan")
    history: Mapped[list[OrderStatusHistory]] = relationship(
        back_populates="order", cascade="all, delete-orphan", order_by="OrderStatusHistory.id"
    )
    payments: Mapped[list[Payment]] = relationship(back_populates="order", cascade="all, delete-orphan")
    review: Mapped[Review | None] = relationship(back_populates="order", uselist=False)


# 8 -------------------------------------------------------------------------
class OrderItem(Base):
    """Название и цена копируются из меню — старые заказы не меняются вместе с меню."""
    __tablename__ = "order_items"
    __table_args__ = (CheckConstraint("quantity > 0", name="ck_order_item_qty"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"), index=True)
    menu_item_id: Mapped[int | None] = mapped_column(ForeignKey("menu_items.id", ondelete="SET NULL"))
    name: Mapped[str] = mapped_column(String(120))
    price: Mapped[int] = mapped_column(Integer)
    quantity: Mapped[int] = mapped_column(Integer)

    order: Mapped[Order] = relationship(back_populates="items")


# 9 -------------------------------------------------------------------------
class OrderStatusHistory(Base):
    """Кто, когда и куда перевёл заказ — включая отклонённые попытки."""
    __tablename__ = "order_status_history"

    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"), index=True)
    from_status: Mapped[OrderStatus | None] = mapped_column(_enum(OrderStatus))
    to_status: Mapped[OrderStatus] = mapped_column(_enum(OrderStatus))
    result: Mapped[TransitionResult] = mapped_column(_enum(TransitionResult))
    changed_by_role: Mapped[Role] = mapped_column(_enum(Role))
    changed_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    note: Mapped[str | None] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)

    order: Mapped[Order] = relationship(back_populates="history")


# 10 ------------------------------------------------------------------------
class Courier(Base):
    __tablename__ = "couriers"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True)
    transport: Mapped[str] = mapped_column(String(30))     # велокурьер / пеший / авто
    rating: Mapped[float] = mapped_column(Float, default=4.8)
    is_on_shift: Mapped[bool] = mapped_column(Boolean, default=False)
    lat: Mapped[float] = mapped_column(Float)
    lng: Mapped[float] = mapped_column(Float)
    shift_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    user: Mapped[User] = relationship(back_populates="courier")
    orders: Mapped[list[Order]] = relationship(back_populates="courier")


# 11 ------------------------------------------------------------------------
class Payment(Base):
    __tablename__ = "payments"

    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"), index=True)
    method: Mapped[PaymentMethod] = mapped_column(_enum(PaymentMethod))
    amount: Mapped[int] = mapped_column(Integer)
    status: Mapped[PaymentStatus] = mapped_column(_enum(PaymentStatus), default=PaymentStatus.pending)
    provider: Mapped[str] = mapped_column(String(40), default="test-gateway")
    provider_ref: Mapped[str | None] = mapped_column(String(80))
    card_last4: Mapped[str | None] = mapped_column(String(4))
    error: Mapped[str | None] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    order: Mapped[Order] = relationship(back_populates="payments")


# 12 ------------------------------------------------------------------------
class Review(Base):
    __tablename__ = "reviews"
    __table_args__ = (
        UniqueConstraint("order_id", name="uq_review_order"),
        CheckConstraint("restaurant_rating BETWEEN 1 AND 5", name="ck_review_rest"),
        CheckConstraint("courier_rating IS NULL OR courier_rating BETWEEN 1 AND 5", name="ck_review_courier"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"))
    customer_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    restaurant_id: Mapped[int] = mapped_column(ForeignKey("restaurants.id"), index=True)
    courier_id: Mapped[int | None] = mapped_column(ForeignKey("couriers.id"))
    restaurant_rating: Mapped[int] = mapped_column(Integer)
    courier_rating: Mapped[int | None] = mapped_column(Integer)
    comment: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    order: Mapped[Order] = relationship(back_populates="review")
