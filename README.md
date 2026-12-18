# FoodFlow — сервис доставки еды для Астаны

Команда «Темир и Работяги»: Толегенов Темирлан, Сулейменов Олжас, Сапар Диас, Сагатов Таир.

Одна система и четыре роли. **Клиент** заказывает, **ресторан** готовит, **курьер** доставляет, **администратор** управляет. Заказ сам проходит путь от клиента до двери, и каждый участник видит его статус.

## Стек

| Слой | Технологии |
|---|---|
| Интерфейс | HTML, CSS, JavaScript без фреймворков, адаптив под телефон: 4 кабинета и вкладка «Журнал и API» |
| Сервер | Python 3.11+, **FastAPI**, **SQLAlchemy 2.0**, Pydantic 2 |
| База данных | **PostgreSQL**, 12 таблиц, миграции **Alembic**. Для локального запуска есть SQLite |
| Блокировка | **Redis**: назначение курьера идёт под блокировкой. Без Redis работает локальная блокировка |
| Оплата | Тестовый шлюз-заглушка, деньги не списываются |
| Тесты | **pytest**: 31 автотест в 5 группах |

## Быстрый запуск

### Вариант 0. Visual Studio 2022 (Windows)

1. Откройте **Visual Studio Installer → Изменить** и отметьте рабочую нагрузку **«Разработка на Python»**. Отдельно ставить Python не нужно: он ставится вместе с ней.
2. Распакуйте архив и откройте **`FoodFlow.sln`** (File → Open → Project/Solution).
3. Visual Studio увидит `requirements.txt` и предложит **создать виртуальное окружение**. Нажмите «Создать». Если подсказка не появилась: *Обозреватель решений → FoodFlow → Окружения Python → правый клик → Добавить окружение → Виртуальное окружение* (имя `env`, галочка «Установить пакеты из requirements.txt»).
4. Нажмите **F5**. Запустится `run.py`, и браузер откроет http://localhost:8000. Точки останова в коде сервера работают.
5. Тесты находятся в **Test → Test Explorer** → «Run All». Должно получиться 31 из 31.

Без Visual Studio можно дважды кликнуть **`start.bat`**: он сам создаст окружение, поставит пакеты и запустит сайт. Нужен только Python 3.11+ с галочкой «Add to PATH».

### Вариант 1. Локально, без установки БД (SQLite)

```bash
cd backend
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

Откройте <http://localhost:8000>. При первом запуске база заполнится демо-данными. Документация API доступна на <http://localhost:8000/docs> (Swagger).

### Вариант 2. Docker: PostgreSQL + Redis + API

```bash
docker compose up --build
```

Контейнер сам применяет миграции (`alembic upgrade head`), заполняет пустую базу и запускает сервер на <http://localhost:8000>.

### Вариант 3. Свой PostgreSQL и Redis

```bash
cd backend
export DATABASE_URL=postgresql+psycopg://user:pass@localhost:5432/foodflow
export REDIS_URL=redis://localhost:6379/0
alembic upgrade head
python -m app.seed --if-empty
uvicorn app.main:app
```

Все настройки описаны в `.env.example`.

## Демо-аккаунты

У всех аккаунтов пароль `demo123`. В демо-режиме (`DEMO_MODE=1`) кабинеты входят в аккаунт сами, аккаунт переключается списком вверху.

| Роль | Email |
|---|---|
| Клиент | `aidana@foodflow.kz` (Айдана Утеулиева, адреса «Дом» и «Работа») |
| Ресторан | `dastarkhan@`, `ramen-bar@`, `sambi@`, `pasta-vera@`, `burger-loft@`, `coffee-room@`, `sushi-line@`, `tary@`, `chaikhana-nur@` + `foodflow.kz` |
| Курьер | `alisher@`, `dana@`, `erlan@`, `marzhan@` + `foodflow.kz` |
| Админ | `admin@foodflow.kz` |

Демо-данные: 9 ресторанов, 31 категория, 53 блюда, 4 курьера, 3 промокода (`STUDENT10`, `WELCOME500`, а `NIGHT15` выключен). Казы в «Дастархане» стоят в стоп-листе. «Чайхана Нур» работает с 11:00 до 15:00. Кнопка «Сбросить данные» пересоздаёт базу.

Тестовые карты: `4242 4242 4242 4242` проходит, на `4000 0000 0000 0002` банк отказывает.

## Путь заказа: 8 статусов

```
Создан ─► Оплачен ─► Принят ─► Готовится ─► Готов ─► Курьер назначен ─► У курьера ─► Доставлен
клиент    система    ресторан  ресторан     ресторан  система            курьер       курьер
   └──────────┴──────────┴──► Отменён (клиент до оплаты; ресторан/админ/система до начала готовки)
```

* Для каждого статуса задано, куда можно перейти дальше и какая роль это делает (`app/services/status_machine.py`).
* Принять заказ может только ресторан этого заказа, забрать его — только назначенный курьер.
* На запрещённый переход сервер отвечает **409** (на чужой заказ **403**), статус не меняется, а попытка всё равно записывается в `order_status_history` с `result = rejected`.

## Бизнес-правила

| Правило | Где в коде |
|---|---|
| Доставка = 200 ₸ + 47 ₸ за км, округление до 10 ₸; с 18:00 до 21:00 — ×1,5 | `services/pricing.py` |
| Расстояние = по прямой × 1,3 (без платного API карт) | `services/geo.py` |
| Промокод: процент с потолком или сумма, минимальная сумма заказа, лимит использований, вкл/выкл | `services/pricing.py` |
| Минимальная сумма заказа и бесплатная доставка от порога ресторана | `services/pricing.py` |
| Блюдо из стоп-листа заказать нельзя | `services/pricing.py` |
| Название и цена блюда копируются в `order_items`, старые заказы не меняются | `services/orders.py` |
| У ресторана 2 минуты, чтобы принять заказ, иначе система отменяет его и возвращает деньги | `services/orders.py`, фоновая задача в `main.py` |
| Время готовки 15, 25 или 35 минут, после выбора считаются ETA готовности и доставки | `services/orders.py` |
| Курьер выбирается по Score: 60 % близость к ресторану, 25 % рейтинг, 15 % свободность | `services/courier_assign.py` |
| Радиус поиска 5 км, не больше 2 заказов у курьера, назначение под блокировкой Redis | `services/courier_assign.py`, `services/locks.py` |
| Админ может отменить заказ только до начала готовки | `services/status_machine.py` |
| Доставка ко времени — интервалами по 30 минут | `services/orders.py` |

Пример со слайдов: бешбармак 3 200 ₸ + 2 чая по 140 ₸, промокод STUDENT10 (−348 ₸), доставка на 4,1 км стоит 390 ₸. **Итого 3 522 ₸.** Курьер Алишер в 0,5 км от ресторана получает Score **0,93**, Дана в 1,2 км — **0,84**. Оба примера проверяются автотестами.

## База данных: 12 таблиц

`users`, `addresses`, `restaurants`, `categories`, `menu_items`, `promo_codes`, `orders`, `order_items`, `order_status_history`, `couriers`, `payments`, `reviews`. Описание лежит в `backend/app/models.py`, миграция — в `backend/migrations/versions/0001_initial_schema.py`.

История заказа запрашивается так:

```sql
SELECT id, from_status, to_status, result, changed_by_role, created_at
FROM order_status_history WHERE order_id = 1 ORDER BY id;
```

## API (основное)

Полный список с примерами есть в Swagger (`/docs`).

| Метод | Путь | Кто |
|---|---|---|
| POST | `/api/auth/login`, `/api/auth/register` | все |
| GET | `/api/restaurants?q=&cuisine=&min_rating=&max_minutes=&free_delivery=` | все |
| GET | `/api/restaurants/{id}` — меню | все |
| POST | `/api/cart/quote` — расчёт корзины | клиент |
| GET/POST/DELETE | `/api/me/addresses` | клиент |
| POST | `/api/orders`, `/api/orders/{id}/pay`, `/api/orders/{id}/cancel`, `/api/orders/{id}/review` | клиент |
| GET | `/api/orders/{id}`, `/api/orders/{id}/history` | участники заказа |
| POST | `/api/orders/{id}/transition` — общий переход статуса (для журнала) | любая роль |
| GET | `/api/partner/orders?scope=new\|active\|done`, `/api/partner/stats`, `/api/partner/menu` | ресторан |
| POST | `/api/partner/orders/{id}/accept\|reject\|start\|ready` | ресторан |
| PATCH | `/api/partner/menu/{id}` — стоп-лист | ресторан |
| GET | `/api/courier/me`, `/api/courier/history` | курьер |
| POST | `/api/courier/shift`, `/api/courier/orders/{id}/pickup\|deliver` | курьер |
| GET | `/api/admin/dashboard`, `/api/admin/orders`, `/api/admin/restaurants`, `/api/admin/couriers`, `/api/admin/promo-codes`, `/api/admin/tables` | админ |
| POST/PATCH | отмена и назначение заказа, статус ресторана, смена курьера, промокоды | админ |

## Тесты

```bash
cd backend
pytest
```

Результат — **31 passed**:

| Группа | Файл | Тестов |
|---|---|---|
| Статусы | `tests/test_status_machine.py` | 8 |
| Сумма заказа | `tests/test_pricing.py` | 8 |
| Доставка | `tests/test_delivery.py` | 5 |
| Курьер | `tests/test_courier.py` | 7 |
| Сквозной сценарий | `tests/test_e2e.py` | 3 |

Тесты работают на SQLite в памяти, PostgreSQL и Redis для них не нужны.

## Структура проекта

```
foodflow/
├── backend/
│   ├── app/
│   │   ├── main.py              # FastAPI, фоновая задача, раздача фронтенда
│   │   ├── config.py            # настройки и бизнес-константы
│   │   ├── db.py, models.py     # SQLAlchemy, 12 таблиц
│   │   ├── schemas.py           # тела запросов (Pydantic)
│   │   ├── serializers.py       # ответы API
│   │   ├── security.py          # пароли PBKDF2, токены HMAC, роли
│   │   ├── seed.py              # демо-данные
│   │   ├── routers/             # auth, catalog, orders, partner, courier, admin
│   │   └── services/            # status_machine, pricing, geo, courier_assign, locks, payments, orders
│   ├── migrations/              # Alembic
│   ├── tests/                   # 31 автотест
│   ├── requirements.txt
│   └── Dockerfile
├── frontend/                    # index.html, css/, js/ (client, restaurant, courier, admin, journal)
├── FoodFlow.sln                 # решение Visual Studio (backend/FoodFlow.pyproj, запуск — backend/run.py)
├── start.bat                    # запуск двойным кликом на Windows
├── docker-compose.yml
└── .env.example
```

## Что дальше

1. **Реальная оплата.** Заменить `TestGateway` в `services/payments.py` на клиент эквайринга банка с тем же методом `charge()`.
2. **Карта и отзывы.** Подключить маршруты через API карт в `services/geo.py`. Отзывы уже сохраняются (`POST /api/orders/{id}/review`), осталось сделать экран с ними в кабинете ресторана.
3. **Приложение курьера** с геолокацией (`POST /api/courier/location` уже есть) и push-уведомлениями.
4. **Пилот в Астане** с 3–5 ресторанами.
