from __future__ import annotations

from datetime import datetime, timezone

from ..config import LOCAL_TZ


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def aware(dt: datetime | None) -> datetime | None:
    """SQLite отдаёт naive-datetime; считаем, что там всегда UTC."""
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def local(dt: datetime) -> datetime:
    return aware(dt).astimezone(LOCAL_TZ)


def iso(dt: datetime | None) -> str | None:
    return aware(dt).isoformat() if dt else None
