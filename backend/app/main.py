"""FoodFlow — сервис доставки еды для Астаны. Точка входа FastAPI."""
from __future__ import annotations

import asyncio
import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text

from .config import settings
from .db import SessionLocal, engine
from .routers import admin, auth, catalog, courier, orders, partner
from .services.locks import lock_backend
from .services.orders import run_housekeeping

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("foodflow")


async def _housekeeping_loop():
    """Каждые 5 секунд: таймер 2 минуты для ресторанов, неоплаченные заказы, ожидающие курьера."""
    while True:
        await asyncio.sleep(5)
        try:
            def job():
                with SessionLocal() as db:
                    return run_housekeeping(db)
            res = await asyncio.to_thread(job)
            if any(res.values()):
                log.info("housekeeping: %s", res)
        except Exception:  # не даём фоновой задаче упасть
            log.exception("housekeeping failed")


@asynccontextmanager
async def lifespan(app: FastAPI):
    if settings.seed_on_start:
        from .seed import seed_if_empty
        if seed_if_empty():
            log.info("База была пустой — загружены демо-данные")
    task = asyncio.create_task(_housekeeping_loop()) if settings.background_jobs else None
    log.info("FoodFlow запущен: БД=%s, блокировка=%s", settings.database_url.split("://")[0], lock_backend())
    yield
    if task:
        task.cancel()


app = FastAPI(
    title="FoodFlow API",
    version="1.0.0",
    description="Сервис доставки еды: клиент, ресторан, курьер, администратор. "
                "Автомат статусов, расчёт цены, назначение курьера по Score.",
    lifespan=lifespan,
)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

for r in (auth.router, catalog.router, orders.router, partner.router, courier.router, admin.router):
    app.include_router(r)


@app.get("/api/health", tags=["Служебное"])
def health():
    with engine.connect() as c:
        c.execute(text("SELECT 1"))
    return {"status": "ok", "lock": lock_backend()}


@app.exception_handler(TimeoutError)
async def _timeout(_: Request, exc: TimeoutError):
    return JSONResponse(status_code=503, content={"detail": str(exc)})


# --- фронтенд (четыре кабинета) раздаётся тем же сервером ------------------------
if os.path.isdir(settings.frontend_dir):
    app.mount("/static", StaticFiles(directory=settings.frontend_dir), name="static")

    @app.get("/", include_in_schema=False)
    def index():
        return FileResponse(os.path.join(settings.frontend_dir, "index.html"))
