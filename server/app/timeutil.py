from datetime import UTC, datetime


def utcnow() -> datetime:
    """Поточний час UTC без tzinfo (так він зберігається в БД)."""
    return datetime.now(UTC).replace(tzinfo=None)


def iso(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    return dt.replace(microsecond=0).isoformat() + "Z"
