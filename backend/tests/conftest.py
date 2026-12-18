import os

# Тесты — на SQLite в памяти, без Redis и фоновых задач
os.environ["DATABASE_URL"] = "sqlite://"
os.environ["REDIS_URL"] = ""
os.environ["SEED_ON_START"] = "0"
os.environ["BACKGROUND_JOBS"] = "0"

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db import Base, SessionLocal, engine
from app.main import app
from app.models import MenuItem, PaymentMethod, Restaurant, User
from app.seed import seed
from app.services import orders as svc


@pytest.fixture
def db():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    s = SessionLocal()
    seed(s, with_demo_orders=False)
    yield s
    s.close()


@pytest.fixture
def client(db):
    with TestClient(app) as c:
        yield c


def login(client, email):
    r = client.post("/api/auth/login", json={"email": email, "password": "demo123"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def user(db, email) -> User:
    return db.scalar(select(User).where(User.email == email))


def rest(db, slug) -> Restaurant:
    return db.scalar(select(Restaurant).where(Restaurant.slug == slug))


def item(db, slug, name) -> MenuItem:
    return db.scalar(select(MenuItem).where(MenuItem.restaurant_id == rest(db, slug).id, MenuItem.name == name))


def make_order(db, slug="dastarkhan", items=None, method=PaymentMethod.card, address=0, promo=None, pay=True):
    """Заказ Айданы; по умолчанию — бешбармак и 2 чая из «Дастархана», оплачен картой."""
    aidana = user(db, "aidana@foodflow.kz")
    if items is None:
        items = [(item(db, "dastarkhan", "Бешбармак").id, 1), (item(db, "dastarkhan", "Чай с молоком").id, 2)]
    o = svc.create_order(db, aidana, restaurant_id=rest(db, slug).id, items=items,
                         address_id=aidana.addresses[address].id, payment_method=method, promo_code=promo)
    if pay and method == PaymentMethod.card:
        svc.pay_order(db, o, aidana, "4242424242424242")
    return o


def make_ready(db, slug="dastarkhan", **kw):
    o = make_order(db, slug, **kw)
    partner = user(db, f"{slug}@foodflow.kz")
    svc.restaurant_accept(db, o, partner, 15)
    svc.restaurant_start_cooking(db, o, partner)
    svc.restaurant_ready(db, o, partner)
    db.refresh(o)
    return o
