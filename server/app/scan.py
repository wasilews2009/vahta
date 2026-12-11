"""Бізнес-логіка сканування (сценарії п. 5 ТЗ).

Термінал — «тонкий клієнт»: надсилає UID, отримує {status, line1, line2}.
Сесії очікування ключа живуть у пам'яті сервера (по одній на термінал): вони
короткі (15 с) і не мають сенсу після перезапуску.
"""

import threading
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .config import Settings
from .events import Broadcaster
from .models import KeyLog, KeyTag, User, UserTag
from .timeutil import iso, utcnow


def normalize_uid(uid: str) -> str:
    """UID у вигляді HEX без роздільників, великими літерами: '04:a1:b2' -> '04A1B2'."""
    return "".join(ch for ch in uid.upper() if ch in "0123456789ABCDEF")


def oled_safe(text: str) -> str:
    """Шрифт u8g2_font_6x13_t_cyrillic не має «ґ» — замінюємо на «г» (п. 6 ТЗ)."""
    return text.replace("ґ", "г").replace("Ґ", "Г")


@dataclass
class WaitSession:
    user_id: int
    user_name: str
    expires_at: datetime


@dataclass
class DeviceState:
    last_seen: datetime | None = None
    last_unknown_uid: str | None = None
    last_unknown_at: datetime | None = None


@dataclass
class ScanResult:
    status: str
    line1: str
    line2: str = ""

    def as_dict(self) -> dict:
        return {"status": self.status, "line1": oled_safe(self.line1), "line2": oled_safe(self.line2)}


class TerminalState:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.sessions: dict[str, WaitSession] = {}
        self.devices: dict[str, DeviceState] = {}

    def device(self, device_id: str) -> DeviceState:
        return self.devices.setdefault(device_id, DeviceState())

    def touch(self, device_id: str, now: datetime | None = None) -> None:
        self.device(device_id).last_seen = now or utcnow()

    def active_session(self, device_id: str, now: datetime) -> WaitSession | None:
        session = self.sessions.get(device_id)
        if session and session.expires_at > now:
            return session
        self.sessions.pop(device_id, None)
        return None

    def snapshot(self, settings: Settings, now: datetime | None = None) -> list[dict]:
        now = now or utcnow()
        out = []
        for device_id, st in sorted(self.devices.items()):
            session = self.active_session(device_id, now)
            online = st.last_seen is not None and (now - st.last_seen).total_seconds() <= settings.device_offline_seconds
            out.append(
                {
                    "device_id": device_id,
                    "online": online,
                    "last_seen": iso(st.last_seen),
                    "waiting_for": session.user_name if session else None,
                    "session_expires_at": iso(session.expires_at) if session else None,
                    "last_unknown_uid": st.last_unknown_uid,
                }
            )
        return out


def room_label(key_tag: KeyTag) -> str:
    return f"Ауд. {key_tag.room.room_number}"


def handle_scan(
    db: Session,
    state: TerminalState,
    bus: Broadcaster,
    settings: Settings,
    device_id: str,
    raw_uid: str,
    now: datetime | None = None,
) -> ScanResult:
    now = now or utcnow()
    uid = normalize_uid(raw_uid)
    session_len = timedelta(seconds=settings.session_seconds)

    with state.lock:
        state.touch(device_id, now)

        # 1. Перепустка працівника
        user_tag = db.scalar(select(UserTag).where(UserTag.uid == uid))
        if user_tag is not None:
            user = user_tag.user
            if not user_tag.is_active or not user.is_active:
                bus.publish("blocked_tag", {"device_id": device_id, "uid": uid, "kind": "user"})
                return ScanResult("blocked", "МІТКУ ЗАБЛОКОВАНО", "Зверніться до адміністратора")
            state.sessions[device_id] = WaitSession(user.id, user.short_name, now + session_len)
            bus.publish(
                "wait_key",
                {
                    "device_id": device_id,
                    "user_id": user.id,
                    "user_name": user.short_name,
                    "full_name": user.full_name,
                    "expires_at": iso(now + session_len),
                },
            )
            return ScanResult("wait_key", user.short_name, "Прикладіть ключ")

        # 2. Брелок ключа
        key_tag = db.scalar(select(KeyTag).where(KeyTag.uid == uid))
        if key_tag is not None:
            if not key_tag.is_active:
                bus.publish("blocked_tag", {"device_id": device_id, "uid": uid, "kind": "key"})
                return ScanResult("blocked", "БРЕЛОК ЗАБЛОКОВАНО", room_label(key_tag))

            open_log = find_open_log(db, key_tag.id)
            if open_log is not None:
                # Повернення: перепустка не потрібна (п. 5.2)
                open_log.returned_at = now
                db.commit()
                bus.publish("returned", log_to_dict(open_log, settings, now))
                return ScanResult("returned", "ПОВЕРНУТО", room_label(key_tag))

            session = state.active_session(device_id, now)
            if session is None:
                return ScanResult("need_user", "Спочатку прикладіть", "перепустку")

            user = db.get(User, session.user_id)
            reason = key_tag.room.access_denied_reason(user)
            if reason is not None:
                # Сесію не скидаємо: працівник може взяти інші дозволені ключі
                bus.publish(
                    "denied",
                    {"device_id": device_id, "room_number": key_tag.room.room_number,
                     "user_name": user.short_name, "reason": reason},
                )
                return ScanResult("denied", "НЕМАЄ ДОСТУПУ", room_label(key_tag))

            entry = KeyLog(key_tag_id=key_tag.id, user_id=session.user_id, device_id=device_id, issued_at=now)
            db.add(entry)
            try:
                db.commit()
            except IntegrityError:  # гонка з ручною видачею
                db.rollback()
                return ScanResult("error", "Ключ уже видано", room_label(key_tag))
            db.refresh(entry)
            # Мультивидача: продовжуємо сесію ще на 15 с (п. 5.1.5)
            session.expires_at = now + session_len
            data = log_to_dict(entry, settings, now)
            data["session_expires_at"] = iso(session.expires_at)
            bus.publish("issued", data)
            return ScanResult("issued", "ВИДАНО", room_label(key_tag))

        # 3. Невідома мітка — запам'ятовуємо для швидкої реєстрації (п. 4.3)
        dev = state.device(device_id)
        dev.last_unknown_uid = uid
        dev.last_unknown_at = now
        bus.publish("unknown_tag", {"device_id": device_id, "uid": uid, "at": iso(now)})
        return ScanResult("unknown", "НЕВІДОМА МІТКА", uid[:21])


def find_open_log(db: Session, key_tag_id: int) -> KeyLog | None:
    return db.scalar(
        select(KeyLog).where(
            KeyLog.key_tag_id == key_tag_id,
            KeyLog.returned_at.is_(None),
            KeyLog.is_void.is_(False),
        )
    )


def is_overdue(entry: KeyLog, settings: Settings, now: datetime) -> bool:
    if entry.returned_at is not None or entry.is_void:
        return False
    if now - entry.issued_at > timedelta(hours=settings.overdue_hours):
        return True
    # Не повернуто до кінця робочого дня (за локальним часом сервера)
    local_now = datetime.now().astimezone()
    offset = local_now.utcoffset() or timedelta(0)
    issued_local = entry.issued_at + offset
    now_local = now + offset
    end_of_day = issued_local.replace(hour=settings.workday_end_hour, minute=0, second=0, microsecond=0)
    return now_local >= end_of_day or now_local.date() > issued_local.date()


def log_to_dict(entry: KeyLog, settings: Settings, now: datetime | None = None) -> dict:
    now = now or utcnow()
    end = entry.returned_at or now
    room = entry.key_tag.room
    return {
        "id": entry.id,
        "key_tag_id": entry.key_tag_id,
        "room_id": room.id,
        "room_number": room.room_number,
        "floor": room.floor,
        "copy_number": entry.key_tag.copy_number,
        "user_id": entry.user_id,
        "full_name": entry.user.full_name,
        "short_name": entry.user.short_name,
        "phone": entry.user.phone,
        "department": entry.user.department,
        "device_id": entry.device_id,
        "issued_at": iso(entry.issued_at),
        "returned_at": iso(entry.returned_at),
        "duration_seconds": int((end - entry.issued_at).total_seconds()),
        "is_manual": entry.is_manual,
        "is_manual_return": entry.is_manual_return,
        "is_void": entry.is_void,
        "comment": entry.comment,
        "return_comment": entry.return_comment,
        "overdue": is_overdue(entry, settings, now),
        "can_void": can_void(entry, settings, now),
    }


def can_void(entry: KeyLog, settings: Settings, now: datetime) -> bool:
    return (
        entry.is_manual
        and not entry.is_void
        and now - entry.issued_at <= timedelta(minutes=settings.void_window_minutes)
    )
