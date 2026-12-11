"""Структура БД згідно з п. 3.1 ТЗ."""

from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base
from .timeutil import utcnow


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    full_name: Mapped[str] = mapped_column(String(200))
    short_name: Mapped[str] = mapped_column(String(30))  # для OLED-екрана
    department: Mapped[str | None] = mapped_column(String(200))
    phone: Mapped[str | None] = mapped_column(String(50))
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
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)  # архівування, п. 4.3

    key_tags: Mapped[list["KeyTag"]] = relationship(back_populates="room")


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
