"""API апаратного термінала ESP32."""

from fastapi import APIRouter, Depends, Header
from sqlalchemy.orm import Session

from ..config import Settings
from ..deps import get_bus, get_db, get_settings, get_state, require_device
from ..events import Broadcaster
from ..scan import TerminalState, handle_scan
from ..schemas import ScanIn, ScanOut

router = APIRouter(prefix="/api", tags=["terminal"])


@router.post("/scan", response_model=ScanOut, dependencies=[Depends(require_device)])
def scan(
    body: ScanIn,
    db: Session = Depends(get_db),
    state: TerminalState = Depends(get_state),
    bus: Broadcaster = Depends(get_bus),
    settings: Settings = Depends(get_settings),
):
    return handle_scan(db, state, bus, settings, body.device_id, body.uid).as_dict()


@router.get("/health")
def health(
    x_device_id: str | None = Header(default=None),
    state: TerminalState = Depends(get_state),
    bus: Broadcaster = Depends(get_bus),
):
    """Пінг сервера. Якщо термінал передає X-Device-Id — фіксуємо його онлайн-статус."""
    if x_device_id:
        with state.lock:
            was_known = x_device_id in state.devices
            state.touch(x_device_id)
        if not was_known:
            bus.publish("device_online", {"device_id": x_device_id})
    return {"status": "ok"}
