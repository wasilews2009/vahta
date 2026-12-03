import secrets
from collections.abc import Iterator

from fastapi import Depends, Header, HTTPException, Request, status
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from sqlalchemy.orm import Session

from .config import Settings
from .events import Broadcaster
from .scan import TerminalState

_basic = HTTPBasic(realm="Vahta admin")


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_db(request: Request) -> Iterator[Session]:
    yield from request.app.state.database.session()


def get_state(request: Request) -> TerminalState:
    return request.app.state.terminals


def get_bus(request: Request) -> Broadcaster:
    return request.app.state.bus


def require_device(
    x_device_key: str | None = Header(default=None),
    settings: Settings = Depends(get_settings),
) -> None:
    if not x_device_key or not any(secrets.compare_digest(x_device_key, k) for k in settings.device_keys):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Невірний X-Device-Key")


def require_admin(
    credentials: HTTPBasicCredentials = Depends(_basic),
    settings: Settings = Depends(get_settings),
) -> str:
    ok_user = secrets.compare_digest(credentials.username, settings.admin_username)
    ok_pass = secrets.compare_digest(credentials.password, settings.admin_password)
    if not (ok_user and ok_pass):
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            "Невірний логін або пароль",
            headers={"WWW-Authenticate": 'Basic realm="Vahta admin"'},
        )
    return credentials.username
