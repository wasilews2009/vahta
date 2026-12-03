import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app

DEVICE = {"X-Device-Key": "test-key"}
ADMIN = ("admin", "secret")


@pytest.fixture
def app(tmp_path):
    settings = Settings(
        database_url=f"sqlite:///{tmp_path / 'test.db'}",
        device_keys=["test-key"],
        admin_username="admin",
        admin_password="secret",
    )
    return create_app(settings)


@pytest.fixture
def client(app):
    with TestClient(app) as c:
        yield c


@pytest.fixture
def seeded(client):
    """Два працівники, дві аудиторії, у 101 — два комплекти ключів."""
    u1 = client.post("/api/users", auth=ADMIN, json={
        "full_name": "Коваленко Ігор Петрович", "short_name": "Коваленко І.П.",
        "department": "Кафедра фізики", "phone": "+380501112233"}).json()
    u2 = client.post("/api/users", auth=ADMIN, json={
        "full_name": "Ґудзь Олена Василівна", "short_name": "Ґудзь О.В."}).json()
    r101 = client.post("/api/rooms", auth=ADMIN, json={"room_number": "101", "building": "1"}).json()
    r202 = client.post("/api/rooms", auth=ADMIN, json={"room_number": "202", "building": "1"}).json()
    client.post("/api/tags/user", auth=ADMIN, json={"uid": "04:A1:B2:C3:D4:E5:F6", "user_id": u1["id"]})
    client.post("/api/tags/user", auth=ADMIN, json={"uid": "04A1B2C3D4E5F7", "user_id": u1["id"], "tag_type": "sticker"})
    client.post("/api/tags/user", auth=ADMIN, json={"uid": "04000000000002", "user_id": u2["id"]})
    k1 = client.post("/api/tags/key", auth=ADMIN, json={"uid": "04F0000000101A", "room_id": r101["id"]}).json()
    k1b = client.post("/api/tags/key", auth=ADMIN, json={"uid": "04F0000000101B", "room_id": r101["id"], "copy_number": 2}).json()
    k2 = client.post("/api/tags/key", auth=ADMIN, json={"uid": "04F0000000202A", "room_id": r202["id"]}).json()
    return {"u1": u1, "u2": u2, "r101": r101, "r202": r202, "k1": k1, "k1b": k1b, "k2": k2}


def scan(client, uid, device_id="vahta-1"):
    r = client.post("/api/scan", headers=DEVICE, json={"device_id": device_id, "uid": uid})
    assert r.status_code == 200, r.text
    return r.json()
