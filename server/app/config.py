"""Налаштування системи. Усі значення можна перевизначити змінними оточення VAHTA_*."""

import os
from dataclasses import dataclass, field


def _env_list(name: str, default: str) -> list[str]:
    raw = os.getenv(name, default)
    return [item.strip() for item in raw.split(",") if item.strip()]


@dataclass
class Settings:
    # SQLite у режимі WAL для пілоту; для PostgreSQL: postgresql+psycopg://user:pass@host/vahta
    database_url: str = field(default_factory=lambda: os.getenv("VAHTA_DATABASE_URL", "sqlite:///./vahta.db"))
    # Статичні токени терміналів (заголовок X-Device-Key), через кому
    device_keys: list[str] = field(default_factory=lambda: _env_list("VAHTA_DEVICE_KEYS", "change-me-device-key"))
    admin_username: str = field(default_factory=lambda: os.getenv("VAHTA_ADMIN_USER", "admin"))
    admin_password: str = field(default_factory=lambda: os.getenv("VAHTA_ADMIN_PASSWORD", "admin"))
    # Тривалість сесії очікування ключа після прикладання перепустки (сек), п. 5.1
    session_seconds: int = field(default_factory=lambda: int(os.getenv("VAHTA_SESSION_SECONDS", "15")))
    # Ліміт, після якого видача підсвічується червоним (год), п. 4.1
    overdue_hours: float = field(default_factory=lambda: float(os.getenv("VAHTA_OVERDUE_HOURS", "6")))
    # Кінець робочого дня (година за локальним часом сервера), після якої всі видачі прострочені
    workday_end_hour: int = field(default_factory=lambda: int(os.getenv("VAHTA_WORKDAY_END_HOUR", "21")))
    # Вікно для скасування помилкової ручної видачі (хв), п. 4.2
    void_window_minutes: int = field(default_factory=lambda: int(os.getenv("VAHTA_VOID_WINDOW_MINUTES", "5")))
    # Термінал вважається офлайн, якщо не виходив на зв'язок довше (сек)
    device_offline_seconds: int = field(default_factory=lambda: int(os.getenv("VAHTA_DEVICE_OFFLINE_SECONDS", "30")))


settings = Settings()
