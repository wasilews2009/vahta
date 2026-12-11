import sqlite3

from sqlalchemy import inspect

from app.db import Database


def test_building_column_renamed_to_floor(tmp_path):
    path = tmp_path / "old.db"
    con = sqlite3.connect(path)
    con.execute(
        "CREATE TABLE rooms (id INTEGER PRIMARY KEY, room_number VARCHAR(30) UNIQUE, "
        "building VARCHAR(100), is_active BOOLEAN)"
    )
    con.execute("CREATE TABLE users (id INTEGER PRIMARY KEY, full_name VARCHAR(200), short_name VARCHAR(30), "
                "department VARCHAR(200), phone VARCHAR(50), is_active BOOLEAN)")
    con.execute("INSERT INTO users (full_name, short_name, is_active) VALUES ('Іван', 'Іван', 1)")
    con.execute("INSERT INTO rooms (room_number, building, is_active) VALUES ('101', '1', 1)")
    con.commit()
    con.close()

    db = Database(f"sqlite:///{path}")
    db.create_all()
    db.create_all()  # повторний запуск нічого не ламає

    cols = {c["name"] for c in inspect(db.engine).get_columns("rooms")}
    assert {"floor", "note", "restricted", "agp_allowed"} <= cols and "building" not in cols
    from app.models import Room, User

    with db.SessionLocal() as s:
        room = s.query(Room).one()
        assert room.floor == "1" and room.restricted is False and room.agp_allowed is True
        assert s.query(User).one().category == "staff"
