"""АРМ вахтера: активні видачі, ручний режим, сітка аудиторій, стан терміналів."""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from ..config import Settings
from ..deps import get_bus, get_db, get_settings, get_state
from ..events import Broadcaster
from ..models import KeyLog, KeyTag, Room, User
from ..scan import TerminalState, can_void, find_open_log, log_to_dict
from ..schemas import ManualIssueIn, ManualReturnIn
from ..timeutil import utcnow

router = APIRouter(prefix="/api", tags=["dashboard"])


def _open_logs(db: Session) -> list[KeyLog]:
    return list(
        db.scalars(
            select(KeyLog)
            .options(joinedload(KeyLog.user), joinedload(KeyLog.key_tag).joinedload(KeyTag.room))
            .where(KeyLog.returned_at.is_(None), KeyLog.is_void.is_(False))
            .order_by(KeyLog.issued_at)
        )
    )


@router.get("/keys/active")
def active_keys(db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    now = utcnow()
    return [log_to_dict(e, settings, now) for e in _open_logs(db)]


def _compose_comment(reason: str | None, comment: str | None) -> str | None:
    parts = [p.strip() for p in (reason, comment) if p and p.strip()]
    return " — ".join(parts) or None


@router.post("/keys/manual-issue", status_code=status.HTTP_201_CREATED)
def manual_issue(
    body: ManualIssueIn,
    db: Session = Depends(get_db),
    bus: Broadcaster = Depends(get_bus),
    settings: Settings = Depends(get_settings),
):
    user = db.get(User, body.user_id)
    if user is None or not user.is_active:
        raise HTTPException(404, "Працівника не знайдено або архівовано")

    if body.key_tag_id is not None:
        key_tag = db.get(KeyTag, body.key_tag_id)
        if key_tag is None:
            raise HTTPException(404, "Комплект ключів не знайдено")
        if find_open_log(db, key_tag.id) is not None:
            raise HTTPException(409, "Цей ключ уже на руках")
    elif body.room_id is not None:
        room = db.get(Room, body.room_id)
        if room is None:
            raise HTTPException(404, "Аудиторію не знайдено")
        key_tag = None
        for kt in sorted(room.key_tags, key=lambda k: k.copy_number):
            if kt.is_active and find_open_log(db, kt.id) is None:
                key_tag = kt
                break
        if key_tag is None:
            if not room.key_tags:
                raise HTTPException(409, "Для аудиторії не зареєстровано жодного брелока")
            raise HTTPException(409, "Усі комплекти ключів цієї аудиторії на руках")
    else:
        raise HTTPException(422, "Вкажіть room_id або key_tag_id")

    reason = key_tag.room.access_denied_reason(user)
    if reason is not None:
        raise HTTPException(
            403, f"{user.short_name} не має права отримати ключ від ауд. {key_tag.room.room_number} ({reason})"
        )

    entry = KeyLog(
        key_tag_id=key_tag.id,
        user_id=user.id,
        device_id=None,
        is_manual=True,
        comment=_compose_comment(body.reason, body.comment),
    )
    db.add(entry)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Цей ключ уже на руках")
    db.refresh(entry)
    data = log_to_dict(entry, settings)
    bus.publish("issued", data)
    return data


@router.post("/keys/manual-return")
def manual_return(
    body: ManualReturnIn,
    db: Session = Depends(get_db),
    bus: Broadcaster = Depends(get_bus),
    settings: Settings = Depends(get_settings),
):
    entry = db.get(KeyLog, body.log_id)
    if entry is None or entry.is_void:
        raise HTTPException(404, "Видачу не знайдено")
    if entry.returned_at is not None:
        raise HTTPException(409, "Ключ уже повернуто")
    entry.returned_at = utcnow()
    entry.is_manual_return = True
    entry.return_comment = (body.comment or "").strip() or None
    db.commit()
    data = log_to_dict(entry, settings)
    bus.publish("returned", data)
    return data


@router.post("/keys/{log_id}/void")
def void_issue(
    log_id: int,
    db: Session = Depends(get_db),
    bus: Broadcaster = Depends(get_bus),
    settings: Settings = Depends(get_settings),
):
    """«Скасувати помилкову видачу»: лише ручні записи, лише протягом 5 хв (п. 4.2)."""
    entry = db.get(KeyLog, log_id)
    if entry is None:
        raise HTTPException(404, "Видачу не знайдено")
    if not can_void(entry, settings, utcnow()):
        raise HTTPException(409, "Скасування недоступне: лише для ручних видач протягом "
                                 f"{settings.void_window_minutes} хв")
    entry.is_void = True
    db.commit()
    data = log_to_dict(entry, settings)
    bus.publish("voided", data)
    return data


@router.get("/rooms/status")
def rooms_status(db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    """Цифрова ключниця: стан кожної аудиторії."""
    now = utcnow()
    open_by_tag = {e.key_tag_id: e for e in _open_logs(db)}
    rooms = db.scalars(
        select(Room).options(joinedload(Room.key_tags)).where(Room.is_active.is_(True))
    ).unique()
    out = []
    for room in sorted(rooms, key=lambda r: (r.floor is None, _natural(r.floor or ""), _natural(r.room_number))):
        tags = [t for t in room.key_tags if t.is_active]
        issued = [log_to_dict(open_by_tag[t.id], settings, now) for t in tags if t.id in open_by_tag]
        out.append(
            {
                "id": room.id,
                "room_number": room.room_number,
                "floor": room.floor,
                "note": room.note,
                "restricted": room.restricted,
                "agp_allowed": room.agp_allowed,
                "allowed_user_ids": room.allowed_user_ids,
                "copies_total": len(tags),
                "copies_available": len(tags) - len(issued),
                "issued": issued,
                "state": "no_keys" if not tags else ("available" if len(issued) < len(tags) else "issued"),
            }
        )
    return out


def _natural(s: str):
    import re

    return [int(p) if p.isdigit() else p for p in re.split(r"(\d+)", s)]


@router.get("/devices")
def devices(state: TerminalState = Depends(get_state), settings: Settings = Depends(get_settings)):
    with state.lock:
        return state.snapshot(settings)
