"""Структура БД згідно з п. 3.1 ТЗ."""

from datetime import datetime

from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Index, Integer, String, Table, Text, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base
from .timeutil import utcnow


# Категорії працівників
CATEGORY_STAFF = "staff"  # викладачі, співробітники
CATEGORY_AGP = "agp"  # адміністративно-господарський персонал (прибиральниці, електрики, майстри…)

# Перелік працівників, яким дозволено ключ від аудиторії з обмеженим доступом
room_access = Table(
    "room_access",
    Base.metadata,
    Column("room_id", ForeignKey("rooms.id", ondelete="CASCADE"), primary_key=True),
    Column("user_id", ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    full_name: Mapped[str] = mapped_column(String(200))
    short_name: Mapped[str] = mapped_column(String(30))  # для OLED-екрана
    department: Mapped[str | None] = mapped_column(String(200))
    phone: Mapped[str | None] = mapped_column(String(50))
    category: Mapped[str] = mapped_column(String(16), default=CATEGORY_STAFF, server_default=CATEGORY_STAFF)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    tags: Mapped[list["UserTag"]] = relationship(back_populates="user")


class UserTag(Base):
    __tablename__ = "user_tags"

    id: Mapped[int] = mapped_column(primary_key=True)
    uid: Mapped[str] = mapped_column(String(32), unique=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    tag_type: Mapped[str] = mapped_column(String(16), default="card")  # card / sticker
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    user: Mapped[User] = relationship(back_populates="tags")


class Room(Base):
    __tablename__ = "rooms"

    id: Mapped[int] = mapped_column(primary_key=True)
    room_number: Mapped[str] = mapped_column(String(30), unique=True)
    floor: Mapped[str | None] = mapped_column(String(100))
    note: Mapped[str | None] = mapped_column(Text)  # що є в аудиторії (обладнання тощо)
    # Обмежений доступ: ключ видається лише працівникам з переліку allowed_users
    restricted: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    # Ключ можна видавати адміністративно-господарському персоналу
    agp_allowed: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)  # архівування, п. 4.3

    key_tags: Mapped[list["KeyTag"]] = relationship(back_populates="room")
    allowed_users: Mapped[list[User]] = relationship(secondary=room_access)

    @property
    def allowed_user_ids(self) -> list[int]:
        return sorted(u.id for u in self.allowed_users)

    def access_denied_reason(self, user: User) -> str | None:
        """None — ключ видати можна; інакше коротка причина відмови."""
        if user.category == CATEGORY_AGP:
            if self.agp_allowed or (self.restricted and user in self.allowed_users):
                return None
            return "аудиторія закрита для АГП"
        if self.restricted and user not in self.allowed_users:
            return "немає в переліку дозволених"
        return None


class KeyTag(Base):
    __tablename__ = "key_tags"

    id: Mapped[int] = mapped_column(primary_key=True)
    uid: Mapped[str] = mapped_column(String(32), unique=True)
    room_id: Mapped[int] = mapped_column(ForeignKey("rooms.id"))
    copy_number: Mapped[int] = mapped_column(Integer, default=1)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    room: Mapped[Room] = relationship(back_populates="key_tags")


class KeyLog(Base):
    __tablename__ = "key_logs"

    id: Mapped[int] = mapped_column(primary_key=True)
    key_tag_id: Mapped[int] = mapped_column(ForeignKey("key_tags.id"))
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    device_id: Mapped[str | None] = mapped_column(String(64))
    issued_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    returned_at: Mapped[datetime | None] = mapped_column(DateTime)
    is_manual: Mapped[bool] = mapped_column(Boolean, default=False)
    # ручне повернення фіксується окремо, щоб в аудиті було видно обидві дії
    is_manual_return: Mapped[bool] = mapped_column(Boolean, default=False)
    is_void: Mapped[bool] = mapped_column(Boolean, default=False)
    comment: Mapped[str | None] = mapped_column(Text)
    return_comment: Mapped[str | None] = mapped_column(Text)

    key_tag: Mapped[KeyTag] = relationship()
    user: Mapped[User] = relationship()

    __table_args__ = (
        # Частковий унікальний індекс: один ключ не може бути виданий двічі одночасно
        Index(
            "uq_key_logs_open",
            "key_tag_id",
            unique=True,
            sqlite_where=text("returned_at IS NULL AND is_void = 0"),
            postgresql_where=text("returned_at IS NULL AND is_void = false"),
        ),
    )
