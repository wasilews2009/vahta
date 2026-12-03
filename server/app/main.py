import asyncio
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .config import Settings, settings as default_settings
from .db import Database
from .events import Broadcaster
from .routers import admin, keys, logs, terminal
from .scan import TerminalState

STATIC_DIR = Path(__file__).parent / "static"


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or default_settings
    database = Database(settings.database_url)
    database.create_all()
    bus = Broadcaster()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        bus.bind_loop(asyncio.get_running_loop())
        yield

    app = FastAPI(title="Vahta — облік ключів", version="0.1.0", lifespan=lifespan)
    app.state.settings = settings
    app.state.database = database
    app.state.bus = bus
    app.state.terminals = TerminalState()

    for r in (terminal.router, keys.router, logs.router, admin.router):
        app.include_router(r)

    @app.websocket("/ws/dashboard")
    async def ws_dashboard(ws: WebSocket):
        await bus.connect(ws)
        try:
            while True:
                await ws.receive_text()  # клієнт може слати ping
        except WebSocketDisconnect:
            bus.disconnect(ws)

    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

    @app.get("/", include_in_schema=False)
    def index():
        return FileResponse(STATIC_DIR / "index.html")

    @app.get("/admin", include_in_schema=False)
    def admin_page():
        return FileResponse(STATIC_DIR / "admin.html")

    return app


app = create_app()
