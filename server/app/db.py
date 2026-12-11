from collections.abc import Iterator

from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker


class Base(DeclarativeBase):
    pass


def make_engine(url: str) -> Engine:
    kwargs: dict = {}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
    engine = create_engine(url, **kwargs)

    if url.startswith("sqlite"):

        @event.listens_for(engine, "connect")
        def _sqlite_pragmas(dbapi_conn, _record):  # pragma: no cover - trivial
            cur = dbapi_conn.cursor()
            if ":memory:" not in url:
                cur.execute("PRAGMA journal_mode=WAL")
            cur.execute("PRAGMA foreign_keys=ON")
            cur.execute("PRAGMA busy_timeout=5000")
            cur.close()

    return engine


class Database:
    """Тримає engine і фабрику сесій; дозволяє підміняти БД у тестах."""

    def __init__(self, url: str):
        self.engine = make_engine(url)
        self.SessionLocal = sessionmaker(bind=self.engine, expire_on_commit=False)

    def create_all(self) -> None:
        from . import models  # noqa: F401  (реєстрація моделей)

        self._migrate()
        Base.metadata.create_all(self.engine)

    def _migrate(self) -> None:
        """Прості міграції наявної БД (без Alembic)."""
        insp = inspect(self.engine)
        if "rooms" in insp.get_table_names():
            cols = {c["name"] for c in insp.get_columns("rooms")}
            with self.engine.begin() as conn:
                # 2026-12: «Корпус» аудиторії замінено на «Поверх»
                if "building" in cols and "floor" not in cols:
                    conn.execute(text("ALTER TABLE rooms RENAME COLUMN building TO floor"))
                # 2026-12: примітка до аудиторії
                if "note" not in cols:
                    conn.execute(text("ALTER TABLE rooms ADD COLUMN note TEXT"))
                # 2026-12: права доступу до ключів
                if "restricted" not in cols:
                    conn.execute(text("ALTER TABLE rooms ADD COLUMN restricted BOOLEAN NOT NULL DEFAULT FALSE"))
                if "agp_allowed" not in cols:
                    conn.execute(text("ALTER TABLE rooms ADD COLUMN agp_allowed BOOLEAN NOT NULL DEFAULT TRUE"))
        if "users" in insp.get_table_names():
            ucols = {c["name"] for c in insp.get_columns("users")}
            if "category" not in ucols:
                with self.engine.begin() as conn:
                    conn.execute(text("ALTER TABLE users ADD COLUMN category VARCHAR(16) NOT NULL DEFAULT 'staff'"))

    def session(self) -> Iterator[Session]:
        db = self.SessionLocal()
        try:
            yield db
        finally:
            db.close()
