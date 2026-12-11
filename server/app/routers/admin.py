"""Довідники та мітки. Читання відкрите для АРМ вахтера (автодоповнення, сітка),
зміни — лише для адміністратора (HTTP Basic)."""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..deps import get_db, get_state, require_admin
from ..models import KeyTag, Room, User, UserTag
from ..scan import TerminalState, normalize_uid
from ..schemas import (
    KeyTagIn,
    RoomIn,
    RoomOut,
    RoomPatch,
    TagOut,
    UserIn,
    UserOut,
    UserPatch,
    UserTagIn,
)
from ..timeutil import iso

router = APIRouter(prefix="/api", tags=["admin"])
admin = [Depends(require_admin)]


# ---------- Працівники ----------

@router.get("/users", response_model=list[UserOut])
def list_users(q: str | None = None, include_inactive: bool = False, limit: int = 1000,
               db: Session = Depends(get_db)):
    stmt = select(User)
    if not include_inactive:
        stmt = stmt.where(User.is_active.is_(True))
    if q:
        # SQLite lower() не працює з кирилицею — порівнюємо в Python
        needle = q.strip().casefold()
        users = [u for u in db.scalars(stmt.order_by(User.full_name))
                 if needle in u.full_name.casefold() or needle in u.short_name.casefold()]
        return users[:limit]
    return list(db.scalars(stmt.order_by(User.full_name).limit(limit)))


@router.post("/users", response_model=UserOut, status_code=201, dependencies=admin)
def create_user(body: UserIn, db: Session = Depends(get_db)):
    user = User(**body.model_dump())
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


@router.get("/users/{user_id}", response_model=UserOut)
def get_user(user_id: int, db: Session = Depends(get_db)):
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(404, "Працівника не знайдено")
    return user


@router.patch("/users/{user_id}", response_model=UserOut, dependencies=admin)
def update_user(user_id: int, body: UserPatch, db: Session = Depends(get_db)):
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(404, "Працівника не знайдено")
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(user, k, v)
    db.commit()
    return user


@router.delete("/users/{user_id}", response_model=UserOut, dependencies=admin)
def archive_user(user_id: int, db: Session = Depends(get_db)):
    """Архівування (is_active = false) — історія видач зберігається."""
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(404, "Працівника не знайдено")
    user.is_active = False
    db.commit()
    return user


# ---------- Аудиторії ----------

@router.get("/rooms", response_model=list[RoomOut])
def list_rooms(include_inactive: bool = False, db: Session = Depends(get_db)):
    stmt = select(Room).order_by(Room.floor, Room.room_number)
    if not include_inactive:
        stmt = stmt.where(Room.is_active.is_(True))
    return list(db.scalars(stmt))


def _set_allowed_users(db: Session, room: Room, user_ids: list[int]) -> None:
    users = list(db.scalars(select(User).where(User.id.in_(set(user_ids))))) if user_ids else []
    if len(users) != len(set(user_ids)):
        raise HTTPException(422, "Серед дозволених працівників є неіснуючі")
    room.allowed_users = users


@router.post("/rooms", response_model=RoomOut, status_code=201, dependencies=admin)
def create_room(body: RoomIn, db: Session = Depends(get_db)):
    data = body.model_dump()
    user_ids = data.pop("allowed_user_ids")
    room = Room(**data)
    _set_allowed_users(db, room, user_ids)
    db.add(room)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Аудиторія з таким номером уже існує")
    db.refresh(room)
    return room


@router.patch("/rooms/{room_id}", response_model=RoomOut, dependencies=admin)
def update_room(room_id: int, body: RoomPatch, db: Session = Depends(get_db)):
    room = db.get(Room, room_id)
    if room is None:
        raise HTTPException(404, "Аудиторію не знайдено")
    data = body.model_dump(exclude_unset=True)
    if "allowed_user_ids" in data:
        _set_allowed_users(db, room, data.pop("allowed_user_ids") or [])
    for k, v in data.items():
        setattr(room, k, v)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Аудиторія з таким номером уже існує")
    return room


@router.delete("/rooms/{room_id}", response_model=RoomOut, dependencies=admin)
def archive_room(room_id: int, db: Session = Depends(get_db)):
    room = db.get(Room, room_id)
    if room is None:
        raise HTTPException(404, "Аудиторію не знайдено")
    room.is_active = False
    db.commit()
    return room


# ---------- Мітки ----------

def _uid_taken(db: Session, uid: str) -> bool:
    return (
        db.scalar(select(func.count()).select_from(UserTag).where(UserTag.uid == uid))
        or db.scalar(select(func.count()).select_from(KeyTag).where(KeyTag.uid == uid))
    ) > 0


def _user_tag_out(t: UserTag) -> TagOut:
    return TagOut(kind="user", id=t.id, uid=t.uid, is_active=t.is_active, user_id=t.user_id, tag_type=t.tag_type)


def _key_tag_out(t: KeyTag) -> TagOut:
    return TagOut(kind="key", id=t.id, uid=t.uid, is_active=t.is_active, room_id=t.room_id,
                  copy_number=t.copy_number)


@router.get("/tags", response_model=list[TagOut], dependencies=admin)
def list_tags(user_id: int | None = None, room_id: int | None = None, db: Session = Depends(get_db)):
    out: list[TagOut] = []
    if room_id is None:
        stmt = select(UserTag)
        if user_id is not None:
            stmt = stmt.where(UserTag.user_id == user_id)
        out += [_user_tag_out(t) for t in db.scalars(stmt)]
    if user_id is None:
        stmt = select(KeyTag)
        if room_id is not None:
            stmt = stmt.where(KeyTag.room_id == room_id)
        out += [_key_tag_out(t) for t in db.scalars(stmt)]
    return out


@router.post("/tags/user", response_model=TagOut, status_code=201, dependencies=admin)
def add_user_tag(body: UserTagIn, db: Session = Depends(get_db)):
    uid = normalize_uid(body.uid)
    if len(uid) < 8:
        raise HTTPException(422, "UID має містити щонайменше 4 байти (8 HEX-символів)")
    if db.get(User, body.user_id) is None:
        raise HTTPException(404, "Працівника не знайдено")
    if _uid_taken(db, uid):
        raise HTTPException(409, "Ця мітка вже зареєстрована")
    tag = UserTag(uid=uid, user_id=body.user_id, tag_type=body.tag_type)
    db.add(tag)
    db.commit()
    db.refresh(tag)
    return _user_tag_out(tag)


@router.post("/tags/key", response_model=TagOut, status_code=201, dependencies=admin)
def add_key_tag(body: KeyTagIn, db: Session = Depends(get_db)):
    uid = normalize_uid(body.uid)
    if len(uid) < 8:
        raise HTTPException(422, "UID має містити щонайменше 4 байти (8 HEX-символів)")
    if db.get(Room, body.room_id) is None:
        raise HTTPException(404, "Аудиторію не знайдено")
    if _uid_taken(db, uid):
        raise HTTPException(409, "Ця мітка вже зареєстрована")
    tag = KeyTag(uid=uid, room_id=body.room_id, copy_number=body.copy_number)
    db.add(tag)
    db.commit()
    db.refresh(tag)
    return _key_tag_out(tag)


@router.patch("/tags/{uid}/deactivate", response_model=TagOut, dependencies=admin)
def deactivate_tag(uid: str, db: Session = Depends(get_db)):
    """Блокування втраченої мітки без втрати історії."""
    uid = normalize_uid(uid)
    tag = db.scalar(select(UserTag).where(UserTag.uid == uid))
    if tag is not None:
        tag.is_active = False
        db.commit()
        return _user_tag_out(tag)
    ktag = db.scalar(select(KeyTag).where(KeyTag.uid == uid))
    if ktag is not None:
        ktag.is_active = False
        db.commit()
        return _key_tag_out(ktag)
    raise HTTPException(404, "Мітку не знайдено")


@router.get("/devices/{device_id}/last-unknown", dependencies=admin)
def last_unknown(device_id: str, state: TerminalState = Depends(get_state)):
    with state.lock:
        dev = state.devices.get(device_id)
        if dev is None or dev.last_unknown_uid is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Невідомих міток ще не прикладали")
        return {"device_id": device_id, "uid": dev.last_unknown_uid, "at": iso(dev.last_unknown_at)}
