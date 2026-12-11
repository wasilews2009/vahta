"""Права доступу до ключів: обмежений доступ, АГП, кількість ключів на руках."""

from .conftest import ADMIN, scan

U1_CARD = "04A1B2C3D4E5F6"
U2_CARD = "04000000000002"


def issue(client, user_id, room_id):
    return client.post("/api/keys/manual-issue", json={"user_id": user_id, "room_id": room_id})


def test_restricted_room_allows_only_listed_users(client, seeded):
    r101, u1, u2 = seeded["r101"], seeded["u1"], seeded["u2"]
    r = client.patch(f"/api/rooms/{r101['id']}", auth=ADMIN,
                     json={"restricted": True, "allowed_user_ids": [u1["id"]]}).json()
    assert r["restricted"] is True and r["allowed_user_ids"] == [u1["id"]]

    # u2 не в переліку — відмова і з термінала, і вручну
    assert scan(client, U2_CARD)["status"] == "wait_key"
    res = scan(client, "04F0000000101A")
    assert res["status"] == "denied" and res["line1"] == "НЕМАЄ ДОСТУПУ"
    assert issue(client, u2["id"], r101["id"]).status_code == 403
    # сесія не скинута: u2 може взяти дозволений ключ
    assert scan(client, "04F0000000202A")["status"] == "issued"

    # u1 у переліку — видається
    assert scan(client, U1_CARD)["status"] == "wait_key"
    assert scan(client, "04F0000000101A")["status"] == "issued"

    # зняття обмеження відкриває доступ усім
    client.patch(f"/api/rooms/{r101['id']}", auth=ADMIN, json={"restricted": False})
    assert issue(client, u2["id"], r101["id"]).status_code == 201


def test_agp_staff_only_where_allowed(client, seeded):
    r101, r202, u2 = seeded["r101"], seeded["r202"], seeded["u2"]
    assert client.patch(f"/api/users/{u2['id']}", auth=ADMIN, json={"category": "agp"}).json()["category"] == "agp"
    client.patch(f"/api/rooms/{r202['id']}", auth=ADMIN, json={"agp_allowed": False})
    # 101: АГП дозволено за замовчуванням, навіть якщо доступ обмежено і u2 немає в переліку
    client.patch(f"/api/rooms/{r101['id']}", auth=ADMIN, json={"restricted": True, "allowed_user_ids": []})
    assert issue(client, u2["id"], r101["id"]).status_code == 201
    # 202: АГП заборонено
    r = issue(client, u2["id"], r202["id"])
    assert r.status_code == 403 and "АГП" in r.json()["detail"]
    assert scan(client, U2_CARD)["status"] == "wait_key"
    assert scan(client, "04F0000000202A")["status"] == "denied"
    # явний дозвіл у переліку обмеженої аудиторії діє і для АГП
    client.patch(f"/api/rooms/{r202['id']}", auth=ADMIN, json={"restricted": True, "allowed_user_ids": [u2["id"]]})
    assert issue(client, u2["id"], r202["id"]).status_code == 201


def test_one_user_can_hold_any_number_of_keys(client, seeded):
    u1 = seeded["u1"]
    assert scan(client, U1_CARD)["status"] == "wait_key"
    for uid in ("04F0000000101A", "04F0000000101B", "04F0000000202A"):
        assert scan(client, uid)["status"] == "issued"
    active = client.get("/api/keys/active").json()
    assert len([e for e in active if e["user_id"] == u1["id"]]) == 3


def test_room_access_validation(client, seeded):
    r = client.patch(f"/api/rooms/{seeded['r101']['id']}", auth=ADMIN, json={"allowed_user_ids": [999]})
    assert r.status_code == 422
    assert client.patch(f"/api/users/{seeded['u1']['id']}", auth=ADMIN, json={"category": "boss"}).status_code == 422
