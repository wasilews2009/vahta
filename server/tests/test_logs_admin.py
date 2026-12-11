import csv
import io

from openpyxl import load_workbook

from .conftest import ADMIN, scan

USER1 = "04A1B2C3D4E5F6"
KEY101 = "04F0000000101A"


def test_admin_requires_auth(client):
    assert client.post("/api/users", json={"full_name": "X", "short_name": "X"}).status_code == 401
    assert client.post("/api/users", auth=("admin", "bad"), json={"full_name": "X", "short_name": "X"}).status_code == 401


def test_duplicate_uid_rejected_across_types(client, seeded):
    r = client.post("/api/tags/key", auth=ADMIN, json={"uid": USER1, "room_id": seeded["r101"]["id"]})
    assert r.status_code == 409


def test_logs_filters_and_export(client, seeded):
    scan(client, USER1)
    scan(client, KEY101)
    client.post("/api/keys/manual-issue", json={"user_id": seeded["u2"]["id"], "room_id": seeded["r202"]["id"],
                                                "reason": "Заміна викладача"})
    assert len(client.get("/api/logs").json()) == 2
    assert [e["room_number"] for e in client.get("/api/logs", params={"mode": "manual"}).json()] == ["202"]
    assert [e["room_number"] for e in client.get("/api/logs", params={"mode": "nfc"}).json()] == ["101"]
    assert len(client.get("/api/logs", params={"room_id": seeded["r101"]["id"]}).json()) == 1
    assert len(client.get("/api/logs", params={"user_id": seeded["u2"]["id"]}).json()) == 1

    r = client.get("/api/logs/export", params={"format": "csv"})
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
    rows = list(csv.reader(io.StringIO(r.content.decode("utf-8-sig")), delimiter=";"))
    assert rows[0][0] == "Аудиторія" and len(rows) == 3

    r = client.get("/api/logs/export", params={"format": "xlsx", "mode": "manual"})
    ws = load_workbook(io.BytesIO(r.content)).active
    assert ws.max_row == 2
    assert ws["A2"].value == "202" and ws["J2"].value == "Ручний" and ws["M2"].value == "Заміна викладача"


def test_room_crud(client):
    r = client.post("/api/rooms", auth=ADMIN, json={"room_number": "301", "floor": "2"})
    assert r.status_code == 201
    assert client.post("/api/rooms", auth=ADMIN, json={"room_number": "301"}).status_code == 409
    rid = r.json()["id"]
    assert client.patch(f"/api/rooms/{rid}", auth=ADMIN, json={"floor": "3"}).json()["floor"] == "3"
    client.delete(f"/api/rooms/{rid}", auth=ADMIN)
    assert client.get("/api/rooms").json() == []
    assert len(client.get("/api/rooms", params={"include_inactive": True}).json()) == 1


def test_room_edit_number_floor_note(client, seeded):
    rid = client.post("/api/rooms", auth=ADMIN, json={"room_number": "401", "floor": "4"}).json()["id"]
    r = client.patch(
        f"/api/rooms/{rid}", auth=ADMIN,
        json={"room_number": "401а", "floor": "5", "note": "Комп'ютерний клас, проєктор"},
    ).json()
    assert (r["room_number"], r["floor"], r["note"]) == ("401а", "5", "Комп'ютерний клас, проєктор")
    status = {x["id"]: x for x in client.get("/api/rooms/status").json()}
    assert status[rid]["note"] == "Комп'ютерний клас, проєктор"
    # очищення поверху й примітки
    r = client.patch(f"/api/rooms/{rid}", auth=ADMIN, json={"floor": None, "note": None}).json()
    assert r["floor"] is None and r["note"] is None
    # дубль номера -> 409
    assert client.patch(f"/api/rooms/{rid}", auth=ADMIN, json={"room_number": "101"}).status_code == 409
    # без авторизації -> 401
    assert client.patch(f"/api/rooms/{rid}", json={"note": "x"}).status_code == 401
