"""Журнал історії з фільтрами та експорт у .csv / .xlsx."""

import csv
import io
from datetime import date, datetime, time, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from ..config import Settings
from ..deps import get_db, get_settings
from ..models import KeyLog, KeyTag
from ..scan import log_to_dict
from ..timeutil import utcnow

router = APIRouter(prefix="/api", tags=["logs"])


def _local_offset() -> timedelta:
    return datetime.now().astimezone().utcoffset() or timedelta(0)


def _query_logs(
    db: Session,
    date_from: date | None,
    date_to: date | None,
    room_id: int | None,
    user_id: int | None,
    mode: str | None,
    include_void: bool,
    limit: int | None,
) -> list[KeyLog]:
    q = select(KeyLog).options(
        joinedload(KeyLog.user), joinedload(KeyLog.key_tag).joinedload(KeyTag.room)
    )
    offset = _local_offset()  # дати у фільтрі — локальні, у БД — UTC
    if date_from:
        q = q.where(KeyLog.issued_at >= datetime.combine(date_from, time.min) - offset)
    if date_to:
        q = q.where(KeyLog.issued_at < datetime.combine(date_to + timedelta(days=1), time.min) - offset)
    if room_id:
        q = q.join(KeyLog.key_tag).where(KeyTag.room_id == room_id)
    if user_id:
        q = q.where(KeyLog.user_id == user_id)
    if mode == "nfc":
        q = q.where(KeyLog.is_manual.is_(False))
    elif mode == "manual":
        q = q.where(KeyLog.is_manual.is_(True) | KeyLog.is_manual_return.is_(True))
    if not include_void:
        q = q.where(KeyLog.is_void.is_(False))
    q = q.order_by(KeyLog.issued_at.desc(), KeyLog.id.desc())
    if limit:
        q = q.limit(limit)
    return list(db.scalars(q))


@router.get("/logs")
def logs(
    date_from: date | None = None,
    date_to: date | None = None,
    room_id: int | None = None,
    user_id: int | None = None,
    mode: Literal["nfc", "manual"] | None = None,
    include_void: bool = True,
    limit: int = Query(500, ge=1, le=5000),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    now = utcnow()
    rows = _query_logs(db, date_from, date_to, room_id, user_id, mode, include_void, limit)
    return [log_to_dict(e, settings, now) for e in rows]


EXPORT_COLUMNS = [
    ("Аудиторія", "room_number"),
    ("Корпус", "building"),
    ("Комплект", "copy_number"),
    ("ПІБ", "full_name"),
    ("Підрозділ", "department"),
    ("Телефон", "phone"),
    ("Видано", "issued_local"),
    ("Повернуто", "returned_local"),
    ("Тривалість, хв", "duration_min"),
    ("Видача", "issue_mode"),
    ("Повернення", "return_mode"),
    ("Анульовано", "void"),
    ("Коментар", "comment"),
    ("Примітка до повернення", "return_comment"),
]


def _export_row(e: KeyLog, settings: Settings, now: datetime) -> dict:
    d = log_to_dict(e, settings, now)
    offset = _local_offset()
    fmt = "%Y-%m-%d %H:%M:%S"
    d["issued_local"] = (e.issued_at + offset).strftime(fmt)
    d["returned_local"] = (e.returned_at + offset).strftime(fmt) if e.returned_at else ""
    d["duration_min"] = round(d["duration_seconds"] / 60)
    d["issue_mode"] = "Ручний" if e.is_manual else "NFC"
    d["return_mode"] = "" if not e.returned_at else ("Ручний" if e.is_manual_return else "NFC")
    d["void"] = "так" if e.is_void else ""
    return d


@router.get("/logs/export")
def export_logs(
    format: Literal["csv", "xlsx"] = "xlsx",
    date_from: date | None = None,
    date_to: date | None = None,
    room_id: int | None = None,
    user_id: int | None = None,
    mode: Literal["nfc", "manual"] | None = None,
    include_void: bool = True,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    now = utcnow()
    rows = [
        _export_row(e, settings, now)
        for e in _query_logs(db, date_from, date_to, room_id, user_id, mode, include_void, None)
    ]
    stamp = datetime.now().strftime("%Y%m%d_%H%M")
    if format == "csv":
        buf = io.StringIO()
        w = csv.writer(buf, delimiter=";")
        w.writerow([title for title, _ in EXPORT_COLUMNS])
        for r in rows:
            w.writerow([r.get(k) if r.get(k) is not None else "" for _, k in EXPORT_COLUMNS])
        # BOM — щоб Excel коректно відкрив кирилицю
        content = ("﻿" + buf.getvalue()).encode("utf-8")
        return Response(
            content,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="vahta_log_{stamp}.csv"'},
        )

    from openpyxl import Workbook
    from openpyxl.styles import Font

    wb = Workbook()
    ws = wb.active
    ws.title = "Журнал"
    ws.append([title for title, _ in EXPORT_COLUMNS])
    for cell in ws[1]:
        cell.font = Font(bold=True)
    for r in rows:
        ws.append([r.get(k) for _, k in EXPORT_COLUMNS])
    ws.freeze_panes = "A2"
    for col, width in zip("ABCDEFGHIJKLMN", (11, 10, 9, 32, 20, 16, 20, 20, 13, 9, 11, 11, 40, 30)):
        ws.column_dimensions[col].width = width
    out = io.BytesIO()
    wb.save(out)
    return Response(
        out.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="vahta_log_{stamp}.xlsx"'},
    )
