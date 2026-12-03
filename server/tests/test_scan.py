"""Сценарії п. 5 ТЗ: видача, мультивидача, повернення через NFC."""
from datetime import timedelta

from app.timeutil import utcnow

from .conftest import ADMIN, DEVICE, scan

USER1 = "04A1B2C3D4E5F6"
KEY101 = "04F0000000101A"
KEY202 = "04F0000000202A"


def test_device_key_required(client):
    r = client.post("/api/scan", json={"device_id": "vahta-1", "uid": USER1})
    assert r.status_code == 401
    r = client.post("/api/scan", headers={"X-Device-Key": "wrong"}, json={"device_id": "vahta-1", "uid": USER1})
    assert r.status_code == 401


def test_standard_issue_and_return(client, seeded):
    r = scan(client, "04:a1:b2:c3:d4:e5:f6")  # формат UID нормалізується
    assert r == {"status": "wait_key", "line1": "Коваленко І.П.", "line2": "Прикладіть ключ"}

    r = scan(client, KEY101)
    assert r == {"status": "issued", "line1": "ВИДАНО", "line2": "Ауд. 101"}

    active = client.get("/api/keys/active").json()
    assert len(active) == 1
    assert active[0]["room_number"] == "101"
    assert active[0]["full_name"] == "Коваленко Ігор Петрович"
    assert active[0]["phone"] == "+380501112233"
    assert active[0]["is_manual"] is False

    # повернення — без перепустки
    client.app.state.terminals.sessions.clear()
    r = scan(client, KEY101)
    assert r == {"status": "returned", "line1": "ПОВЕРНУТО", "line2": "Ауд. 101"}
    assert client.get("/api/keys/active").json() == []


def test_multi_issue_extends_session(client, seeded):
    scan(client, USER1)
    sessions = client.app.state.terminals.sessions
    # штучно «зістарюємо» сесію: лишилось 2 секунди
    sessions["vahta-1"].expires_at = utcnow() + timedelta(seconds=2)
    assert scan(client, KEY101)["status"] == "issued"
    assert (sessions["vahta-1"].expires_at - utcnow()).total_seconds() > 10  # продовжено на 15 с
    assert scan(client, KEY202)["status"] == "issued"
    assert len(client.get("/api/keys/active").json()) == 2


def test_key_without_badge_asks_for_badge(client, seeded):
    r = scan(client, KEY101)
    assert r["status"] == "need_user"
    assert "перепустку" in (r["line1"] + r["line2"])


def test_session_expires(client, seeded):
    scan(client, USER1)
    client.app.state.terminals.sessions["vahta-1"].expires_at = utcnow() - timedelta(seconds=1)
    assert scan(client, KEY101)["status"] == "need_user"


def test_sessions_are_per_device(client, seeded):
    scan(client, USER1, device_id="vahta-1")
    assert scan(client, KEY101, device_id="vahta-2")["status"] == "need_user"


def test_unknown_tag_is_remembered_for_registration(client, seeded):
    r = scan(client, "04DEADBEEF0001")
    assert r["status"] == "unknown"
    assert r["line2"] == "04DEADBEEF0001"
    lu = client.get("/api/devices/vahta-1/last-unknown", auth=ADMIN).json()
    assert lu["uid"] == "04DEADBEEF0001"
    # реєструємо одразу як брелок
    r = client.post("/api/tags/key", auth=ADMIN, json={"uid": lu["uid"], "room_id": seeded["r202"]["id"], "copy_number": 2})
    assert r.status_code == 201
    assert scan(client, "04DEADBEEF0001")["status"] == "need_user"


def test_deactivated_tag_is_blocked_and_sticker_still_works(client, seeded):
    assert client.patch(f"/api/tags/{USER1}/deactivate", auth=ADMIN).status_code == 200
    assert scan(client, USER1)["status"] == "blocked"
    # друга мітка того самого працівника (наліпка) працює
    assert scan(client, "04A1B2C3D4E5F7")["status"] == "wait_key"


def test_archived_user_is_blocked(client, seeded):
    client.delete(f"/api/users/{seeded['u1']['id']}", auth=ADMIN)
    assert scan(client, USER1)["status"] == "blocked"


def test_oled_replaces_ghe(client, seeded):
    r = scan(client, "04000000000002")
    assert r["line1"] == "Гудзь О.В."


def test_device_online_status(client, seeded):
    client.get("/api/health", headers={"X-Device-Id": "vahta-1"})
    devices = client.get("/api/devices").json()
    assert devices[0]["device_id"] == "vahta-1" and devices[0]["online"] is True


def test_websocket_broadcasts_events(client, seeded):
    with client.websocket_connect("/ws/dashboard") as ws:
        scan(client, USER1)
        msg = ws.receive_json()
        assert msg["event"] == "wait_key" and msg["data"]["user_name"] == "Коваленко І.П."
        scan(client, KEY101)
        msg = ws.receive_json()
        assert msg["event"] == "issued" and msg["data"]["room_number"] == "101"
        scan(client, KEY101)
        assert ws.receive_json()["event"] == "returned"
