"""Каталог ресторанов, поиск по блюдам, меню, расчёт корзины."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from ..db import get_db
from ..models import Address, Category, MenuItem, Restaurant, User
from ..schemas import QuoteIn
from ..security import current_user
from ..serializers import restaurant_card, restaurant_full
from ..services.geo import road_km
from ..services.orders import quote_for
from ..services.pricing import PricingError

router = APIRouter(prefix="/api", tags=["Каталог"])


@router.get("/cuisines")
def cuisines(db: Session = Depends(get_db)):
    return sorted(set(db.scalars(select(Restaurant.cuisine))))


@router.get("/restaurants")
def list_restaurants(
    q: str | None = Query(None, description="Блюдо, кухня или ресторан"),
    cuisine: list[str] | None = Query(None),
    min_rating: float | None = None,
    max_minutes: int | None = Query(None, description="Доставка не дольше, мин"),
    free_delivery: bool = False,
    lat: float | None = None,
    lng: float | None = None,
    db: Session = Depends(get_db),
):
    rests = db.scalars(select(Restaurant).options(selectinload(Restaurant.items))).all()
    needle = (q or "").strip().lower()
    out = []
    for r in rests:
        matched = None
        if needle:
            dish_hits = [m for m in r.items if needle in m.name.lower()]
            if dish_hits:
                matched = dish_hits
            elif needle not in r.name.lower() and needle not in r.cuisine.lower():
                continue
        if cuisine and r.cuisine not in cuisine:
            continue
        if min_rating is not None and r.rating < min_rating:
            continue
        if free_delivery and r.free_delivery_from is None:
            continue
        dist = road_km(r.lat, r.lng, lat, lng) if lat is not None and lng is not None else None
        card = restaurant_card(r, dist, matched=matched)
        if max_minutes is not None and card["delivery_max"] > max_minutes:
            continue
        out.append(card)
    # открытые выше, закрытые — внизу; внутри — по рейтингу
    out.sort(key=lambda c: (not c["is_open"], -c["rating"], c["name"]))
    return out


@router.get("/restaurants/{rid}")
def get_restaurant(rid: int, lat: float | None = None, lng: float | None = None, db: Session = Depends(get_db)):
    r = db.scalar(select(Restaurant).where(Restaurant.id == rid).options(
        selectinload(Restaurant.categories).selectinload(Category.items)))
    if r is None:
        raise HTTPException(404, "Ресторан не найден")
    dist = road_km(r.lat, r.lng, lat, lng) if lat is not None and lng is not None else None
    return restaurant_full(r, dist)


@router.get("/search/dishes")
def search_dishes(q: str = Query(min_length=2), db: Session = Depends(get_db)):
    items = db.scalars(select(MenuItem).where(func.lower(MenuItem.name).contains(q.strip().lower()))).all()
    return [{"id": m.id, "name": m.name, "price": m.price, "is_available": m.is_available,
             "restaurant_id": m.restaurant_id, "restaurant": m.restaurant.name} for m in items]


@router.post("/cart/quote")
def cart_quote(body: QuoteIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if body.address_id is not None:
        a = db.get(Address, body.address_id)
        if a is None or a.user_id != user.id:
            raise HTTPException(404, "Адрес не найден")
        lat, lng = a.lat, a.lng
    elif body.lat is not None and body.lng is not None:
        lat, lng = body.lat, body.lng
    else:
        raise HTTPException(422, "Нужен адрес доставки")
    try:
        _, q = quote_for(db, body.restaurant_id, [(i.menu_item_id, i.quantity) for i in body.items],
                         lat, lng, body.promo_code)
    except PricingError as e:
        raise HTTPException(422, str(e))
    return q.as_dict()
