"""Ручний режим (п. 4.2) та сумісність із NFC."""
from datetime import timedelta

from app.models import KeyLog

from .conftest import ADMIN, scan

USER1 = "04A1B2C3D4E5F6"
KEY101 = "04F0000000101A"


def test_manual_issue_by_room_picks_free_copy(client, seeded):
    r1 = client.post("/api/keys/manual-issue", json={
        "user_id": seeded["u1"]["id"], "room_id": seeded["r101"]["id"], "reason": "Забув перепустку"})
    assert r1.status_code == 201
    assert r1.json()["is_manual"] is True and r1.json()["comment"] == "Забув перепустку"
    r2 = client.post("/api/keys/manual-issue", json={"user_id": seeded["u2"]["id"], "room_id": seeded["r101"]["id"]})
    assert r2.status_code == 201
    assert {r1.json()["copy_number"], r2.json()["copy_number"]} == {1, 2}
    r3 = client.post("/api/keys/manual-issue", json={"user_id": seeded["u2"]["id"], "room_id": seeded["r101"]["id"]})
    assert r3.status_code == 409


def test_no_double_issue(client, seeded):
    scan(client, USER1)
    scan(client, KEY101)
    r = client.post("/api/keys/manual-issue", json={"user_id": seeded["u2"]["id"], "key_tag_id": seeded["k1"]["id"]})
    assert r.status_code == 409


def test_manual_issue_closed_by_nfc(client, seeded):
    client.post("/api/keys/manual-issue", json={"user_id": seeded["u1"]["id"], "key_tag_id": seeded["k1"]["id"]})
    assert scan(client, KEY101)["status"] == "returned"
    assert client.get("/api/keys/active").json() == []


def test_nfc_issue_closed_manually(client, seeded):
    scan(client, USER1)
    scan(client, KEY101)
    log_id = client.get("/api/keys/active").json()[0]["id"]
    r = client.post("/api/keys/manual-return", json={"log_id": log_id, "comment": "Ключ повернув студент"})
    assert r.status_code == 200
    assert r.json()["is_manual_return"] is True and r.json()["return_comment"] == "Ключ повернув студент"
    assert client.post("/api/keys/manual-return", json={"log_id": log_id}).status_code == 409


def test_void_within_window(client, seeded, app):
    r = client.post("/api/keys/manual-issue", json={"user_id": seeded["u1"]["id"], "room_id": seeded["r202"]["id"]}).json()
    assert r["can_void"] is True
    v = client.post(f"/api/keys/{r['id']}/void")
    assert v.status_code == 200 and v.json()["is_void"] is True
    assert client.get("/api/keys/active").json() == []
    # запис фізично лишається в журналі
    logs = client.get("/api/logs").json()
    assert len(logs) == 1 and logs[0]["is_void"] is True
    # після анулювання ключ знову можна видати
    assert client.post("/api/keys/manual-issue", json={"user_id": seeded["u1"]["id"], "room_id": seeded["r202"]["id"]}).status_code == 201


def test_void_rejected_after_window_and_for_nfc(client, seeded, app):
    r = client.post("/api/keys/manual-issue", json={"user_id": seeded["u1"]["id"], "room_id": seeded["r202"]["id"]}).json()
    with app.state.database.SessionLocal() as db:
        entry = db.get(KeyLog, r["id"])
        entry.issued_at -= timedelta(minutes=6)
        db.commit()
    assert client.post(f"/api/keys/{r['id']}/void").status_code == 409

    scan(client, USER1)
    scan(client, KEY101)
    nfc = [e for e in client.get("/api/keys/active").json() if not e["is_manual"]][0]
    assert client.post(f"/api/keys/{nfc['id']}/void").status_code == 409


def test_overdue_flag(client, seeded, app):
    r = client.post("/api/keys/manual-issue", json={"user_id": seeded["u1"]["id"], "room_id": seeded["r202"]["id"]}).json()
    with app.state.database.SessionLocal() as db:
        db.get(KeyLog, r["id"]).issued_at -= timedelta(hours=7)
        db.commit()
    assert client.get("/api/keys/active").json()[0]["overdue"] is True


def test_rooms_status_grid(client, seeded):
    scan(client, USER1)
    scan(client, KEY101)
    grid = {r["room_number"]: r for r in client.get("/api/rooms/status").json()}
    assert grid["101"]["copies_total"] == 2 and grid["101"]["copies_available"] == 1
    assert grid["101"]["state"] == "available"
    assert grid["101"]["issued"][0]["short_name"] == "Коваленко І.П."
    assert grid["202"]["state"] == "available"


def test_user_search_cyrillic(client, seeded):
    found = client.get("/api/users", params={"q": "кова"}).json()
    assert [u["short_name"] for u in found] == ["Коваленко І.П."]
