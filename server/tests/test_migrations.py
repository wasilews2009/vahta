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
    con.execute("INSERT INTO rooms (room_number, building, is_active) VALUES ('101', '1', 1)")
    con.commit()
    con.close()

    db = Database(f"sqlite:///{path}")
    db.create_all()
    db.create_all()  # повторний запуск нічого не ламає

    cols = {c["name"] for c in inspect(db.engine).get_columns("rooms")}
    assert "floor" in cols and "building" not in cols and "note" in cols
    from app.models import Room

    with db.SessionLocal() as s:
        assert s.query(Room).one().floor == "1"
