"""Демо-данные: 9 ресторанов, 31 категория, 53 блюда, 4 курьера, 3 промокода.

Запуск:  python -m app.seed            — пересоздать таблицы и заполнить
         python -m app.seed --if-empty — заполнить, только если база пустая
Пароль у всех демо-аккаунтов: demo123
"""
from __future__ import annotations

import sys

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from .db import Base, SessionLocal, engine
from .models import (
    Address, Category, Courier, DiscountType, MenuItem, PaymentMethod, PromoCode,
    Restaurant, RestaurantState, Role, User,
)
from .security import hash_password

DEMO_PASSWORD = "demo123"

# name, slug, cuisine, rating, min_order, free_from, opens, closes, cook, color, lat, lng, address, description
RESTAURANTS = [
    ("Дастархан", "dastarkhan", "Казахская", 4.8, 2500, 5000, 0, 24, 25, "#c2602f", 51.1282, 71.4306,
     "ул. Кенесары, 40", "Бешбармак, манты и казы по домашним рецептам"),
    ("Ramen Bar", "ramen-bar", "Азиатская", 4.7, 3000, None, 10, 23, 20, "#b8902f", 51.1325, 71.4120,
     "ул. Бейбитшилик, 25", "Японские рамены на густом бульоне"),
    ("Самбі", "sambi", "Казахская", 4.6, 2000, 4000, 10, 23, 30, "#6f8f4e", 51.1180, 71.4440,
     "пр. Абая, 63", "Национальная кухня и супы"),
    ("Pasta Vera", "pasta-vera", "Итальянская", 4.5, 3000, None, 11, 23, 25, "#b8463a", 51.1105, 71.4280,
     "пр. Туран, 19", "Свежая паста и пицца из печи"),
    ("Burger Loft", "burger-loft", "Бургеры", 4.5, 2000, None, 0, 24, 15, "#c98a3a", 51.1060, 71.4350,
     "пр. Мангилик Ел, 20", "Бургеры из мраморной говядины"),
    ("Coffee Room", "coffee-room", "Кофе и десерты", 4.4, 1500, 3000, 7, 23, 10, "#6b4a35", 51.1240, 71.4250,
     "ул. Достык, 5", "Кофе, завтраки и десерты"),
    ("Sushi Line", "sushi-line", "Азиатская", 4.3, 4000, None, 11, 23, 35, "#4f7f93", 51.0950, 71.4100,
     "ул. Сыганак, 29", "Роллы и сеты"),
    ("Тары", "tary", "Казахская", 4.3, 2000, None, 9, 22, 30, "#8c6d3a", 51.1400, 71.4500,
     "ул. Сарыарка, 12", "Манты, плов и шашлык"),
    ("Чайхана Нур", "chaikhana-nur", "Казахская", 4.4, 3000, None, 11, 15, 30, "#9a8f80", 51.1350, 71.4000,
     "ул. Иманова, 11", "Обеды в чайхане: плов, лагман, казан-кебаб"),
]

# slug → [(категория, [(блюдо, цена, вес, описание, в наличии)])]
MENU = {
    "dastarkhan": [
        ("Горячее", [("Бешбармак", 3200, 450, "Конина и баранина, домашнее тесто, сорпа", True),
                     ("Манты", 2400, 400, "5 штук, говядина с курдюком", True)]),
        ("Мясное", [("Казы", 2900, 200, "Конская колбаса домашнего приготовления", False),
                    ("Куырдак", 2700, 350, "Жаркое из баранины с картофелем", True)]),
        ("Выпечка", [("Баурсаки", 600, 200, "Порция горячих баурсаков", True),
                     ("Самса с говядиной", 550, 150, "Из тандыра", True)]),
        ("Напитки", [("Чай с молоком", 140, 250, "Казахский чай", True)]),
    ],
    "ramen-bar": [
        ("Рамены", [("Тонкоцу рамен", 3400, 550, "Свиной бульон, чашу, яйцо", True),
                    ("Мисо рамен", 3100, 550, "Бульон мисо, кукуруза, курица", True),
                    ("Шою рамен", 3000, 500, "Соевый бульон, говядина", True)]),
        ("Закуски", [("Гёдза", 1800, 180, "6 штук, курица", True),
                     ("Эдамаме", 1200, 150, "С морской солью", True)]),
        ("Напитки", [("Матча латте", 1300, 300, None, True)]),
    ],
    "sambi": [
        ("Горячее", [("Манты с тыквой", 2200, 400, "5 штук", True),
                     ("Лагман", 2300, 450, "Тянутая лапша, говядина", True)]),
        ("Супы", [("Сорпа", 1900, 400, "Бульон из баранины", True),
                  ("Шурпа", 2100, 450, None, True)]),
        ("Салаты", [("Ачичук", 900, 200, "Томаты, лук, перец", True)]),
        ("Напитки", [("Компот", 500, 300, None, True)]),
    ],
    "pasta-vera": [
        ("Паста", [("Карбонара", 3300, 320, "Гуанчиале, пекорино, желток", True),
                   ("Болоньезе", 3100, 350, None, True)]),
        ("Пицца", [("Маргарита", 3500, 480, "30 см", True),
                   ("Пепперони", 3900, 520, "30 см", True)]),
        ("Десерты", [("Тирамису", 1900, 150, None, True),
                     ("Панна-котта", 1600, 140, None, True)]),
    ],
    "burger-loft": [
        ("Бургеры", [("Классический бургер", 2600, 320, "Говядина 150 г", True),
                     ("Чизбургер", 2800, 340, "Двойной чеддер", True),
                     ("Бургер с беконом", 3200, 380, None, True)]),
        ("Закуски", [("Картофель фри", 900, 150, None, True),
                     ("Наггетсы", 1400, 180, "9 штук", True)]),
        ("Напитки", [("Лимонад", 800, 400, "Домашний, цитрус", True)]),
    ],
    "coffee-room": [
        ("Кофе", [("Капучино", 1200, 300, None, True),
                  ("Латте", 1300, 350, None, True)]),
        ("Чай", [("Чай масала", 900, 350, "С молоком и специями", True)]),
        ("Десерты", [("Чизкейк", 1700, 150, "Нью-Йорк", True)]),
        ("Завтраки", [("Сырники", 1900, 220, "Со сметаной и ягодами", True)]),
    ],
    "sushi-line": [
        ("Роллы", [("Филадельфия", 3600, 260, "8 штук", True),
                   ("Калифорния", 3200, 250, "8 штук", True),
                   ("Унаги ролл", 3800, 240, "8 штук", True)]),
        ("Сеты", [("Сет «Классика»", 8900, 980, "32 штуки", True)]),
        ("Супы", [("Мисо-суп", 1100, 300, None, True),
                  ("Том ям", 2900, 400, None, True)]),
    ],
    "tary": [
        ("Горячее", [("Манты с говядиной", 2200, 400, "5 штук", True),
                     ("Плов", 2400, 400, None, True),
                     ("Шашлык из баранины", 3600, 250, None, True)]),
        ("Выпечка", [("Тандыр самса", 650, 160, None, True)]),
        ("Супы", [("Сорпа", 1800, 400, None, True)]),
        ("Напитки", [("Айран", 400, 300, None, True)]),
    ],
    "chaikhana-nur": [
        ("Горячее", [("Плов чайханский", 2600, 400, None, True),
                     ("Лагман", 2400, 450, None, True),
                     ("Казан-кебаб", 3400, 350, None, True)]),
        ("Супы", [("Шурпа", 2200, 450, None, True)]),
        ("Напитки", [("Чай зелёный", 500, 600, "Чайник", True)]),
    ],
}

# name, email, phone, transport, rating, on_shift, lat, lng
COURIERS = [
    ("Алишер Касымов", "alisher@foodflow.kz", "+7 701 245 18 33", "Велокурьер", 4.9, True, 51.1316, 71.4318),
    ("Дана Ахметова", "dana@foodflow.kz", "+7 702 318 44 10", "Пеший курьер", 4.7, True, 51.1214, 71.4388),
    ("Ерлан Жумабаев", "erlan@foodflow.kz", "+7 705 900 12 77", "Авто", 4.6, False, 51.1150, 71.4200),
    ("Маржан Сейткали", "marzhan@foodflow.kz", "+7 747 111 52 08", "Велокурьер", 4.8, True, 51.1050, 71.4400),
]


def seed(db: Session, with_demo_orders: bool = True) -> None:
    pw = hash_password(DEMO_PASSWORD)

    rest_by_slug: dict[str, Restaurant] = {}
    for (name, slug, cuisine, rating, min_order, free_from, opens, closes, cook, color, lat, lng,
         addr, desc) in RESTAURANTS:
        r = Restaurant(name=name, slug=slug, cuisine=cuisine, rating=rating, min_order=min_order,
                       free_delivery_from=free_from, opens_at=opens, closes_at=closes, avg_cook_min=cook,
                       color=color, lat=lat, lng=lng, address=addr, description=desc,
                       state=RestaurantState.open)
        db.add(r)
        rest_by_slug[slug] = r
    db.flush()

    for slug, cats in MENU.items():
        r = rest_by_slug[slug]
        for pos, (cname, items) in enumerate(cats):
            c = Category(restaurant_id=r.id, name=cname, position=pos)
            db.add(c)
            db.flush()
            for iname, price, weight, desc, available in items:
                db.add(MenuItem(restaurant_id=r.id, category_id=c.id, name=iname, price=price,
                                weight_g=weight, description=desc, is_available=available))

    db.add(User(email="admin@foodflow.kz", password_hash=pw, full_name="Администратор FoodFlow",
                phone="+7 717 200 00 00", role=Role.admin))
    aidana = User(email="aidana@foodflow.kz", password_hash=pw, full_name="Айдана Утеулиева",
                  phone="+7 707 555 21 40", role=Role.customer)
    db.add(aidana)
    db.flush()
    db.add_all([
        Address(user_id=aidana.id, label="Дом", street="пр. Кабанбай батыра, 53", apartment="214",
                floor="7", courier_comment="Код домофона 214К, позвонить за 5 минут", lat=51.1010, lng=71.4176),
        Address(user_id=aidana.id, label="Работа", street="ул. Сыганак, 18", entrance="2",
                courier_comment="БЦ «Нурсая», сказать на ресепшене", lat=51.1265, lng=71.4215),
    ])
    for slug, r in rest_by_slug.items():
        db.add(User(email=f"{slug}@foodflow.kz", password_hash=pw, full_name=f"Менеджер «{r.name}»",
                    phone="+7 717 200 10 %02d" % r.id, role=Role.restaurant, restaurant_id=r.id))
    for name, email, phone, transport, rating, on_shift, lat, lng in COURIERS:
        u = User(email=email, password_hash=pw, full_name=name, phone=phone, role=Role.courier)
        db.add(u)
        db.flush()
        db.add(Courier(user_id=u.id, transport=transport, rating=rating, is_on_shift=on_shift, lat=lat, lng=lng))

    db.add_all([
        PromoCode(code="STUDENT10", description="Скидка 10 % для студентов", discount_type=DiscountType.percent,
                  value=10, max_discount=1000, min_order=2000, usage_limit=500),
        PromoCode(code="WELCOME500", description="500 ₸ на первый заказ", discount_type=DiscountType.fixed,
                  value=500, min_order=3000, usage_limit=100),
        PromoCode(code="NIGHT15", description="Ночная скидка 15 %", discount_type=DiscountType.percent,
                  value=15, max_discount=1500, min_order=4000, is_active=False),
    ])
    db.commit()

    if with_demo_orders:
        _demo_orders(db, aidana, rest_by_slug)


def _demo_orders(db: Session, aidana: User, rests: dict[str, Restaurant]) -> None:
    """Пара доставленных заказов, чтобы кабинеты и журнал не были пустыми."""
    from fastapi import HTTPException

    from .models import OrderStatus
    from .services import orders as svc
    from .services import status_machine as sm

    def item(slug, name):
        return db.scalar(select(MenuItem).where(MenuItem.restaurant_id == rests[slug].id, MenuItem.name == name))

    home, work = aidana.addresses[0], aidana.addresses[1]
    partner = {s: db.scalar(select(User).where(User.email == f"{s}@foodflow.kz")) for s in rests}

    def run(slug, items, address, method, promo=None):
        o = svc.create_order(db, aidana, restaurant_id=rests[slug].id, items=items, address_id=address.id,
                             payment_method=method, promo_code=promo)
        if method == PaymentMethod.card:
            svc.pay_order(db, o, aidana, "4242 4242 4242 4242")
        svc.restaurant_accept(db, o, partner[slug], 25)
        svc.restaurant_start_cooking(db, o, partner[slug])
        svc.restaurant_ready(db, o, partner[slug])
        if o.courier is None:
            return o
        cu = o.courier.user
        svc.courier_pickup(db, o, cu)
        svc.courier_deliver(db, o, cu)
        return o

    run("burger-loft", [(item("burger-loft", "Чизбургер").id, 2), (item("burger-loft", "Картофель фри").id, 1)],
        work, PaymentMethod.cash)
    o = run("dastarkhan", [(item("dastarkhan", "Бешбармак").id, 1), (item("dastarkhan", "Чай с молоком").id, 2)],
            home, PaymentMethod.card, "STUDENT10")
    # Клиент пробует «принять» уже доставленный заказ → 409, попытка остаётся в журнале
    if o.status == OrderStatus.delivered:
        try:
            sm.transition(db, o, OrderStatus.accepted, Role.customer, aidana)
        except HTTPException:
            pass

    # Вернуть курьеров на стартовые точки
    for _name, email, _phone, _tr, _rating, on_shift, lat, lng in COURIERS:
        c = db.scalar(select(Courier).join(User).where(User.email == email))
        c.lat, c.lng, c.is_on_shift = lat, lng, on_shift
    db.commit()


def reset_and_seed(with_demo_orders: bool = True) -> None:
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        seed(db, with_demo_orders)


def seed_if_empty() -> bool:
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        if db.scalar(select(User.id).limit(1)) is not None:
            return False
        seed(db)
        return True


if __name__ == "__main__":
    if "--if-empty" in sys.argv:
        print("Заполнено" if seed_if_empty() else "База уже заполнена")
    else:
        reset_and_seed()
        with SessionLocal() as db:
            for t in Base.metadata.tables:
                print(f"{t:22} {db.execute(text(f'SELECT COUNT(*) FROM \"{t}\"')).scalar()}")
