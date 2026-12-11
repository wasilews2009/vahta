"""Заповнює БД демонстраційними даними: python seed_demo.py"""
from app.config import settings
from app.db import Database
from app.models import KeyTag, Room, User, UserTag

db_ = Database(settings.database_url)
db_.create_all()
with db_.SessionLocal() as db:
    if db.query(User).count():
        print("БД уже містить дані — пропускаю")
        raise SystemExit
    people = [
        ("Коваленко Ігор Петрович", "Коваленко І.П.", "Кафедра фізики", "+380501112233", "04A1B2C3D4E501"),
        ("Шевчук Марія Олегівна", "Шевчук М.О.", "Кафедра математики", "+380671234567", "04A1B2C3D4E502"),
        ("Бондар Андрій Іванович", "Бондар А.І.", "Деканат", "+380931112244", "04A1B2C3D4E503"),
        ("Ґудзь Олена Василівна", "Ґудзь О.В.", "Кафедра історії", "+380662223344", "04A1B2C3D4E504"),
    ]
    for full, short, dep, phone, uid in people:
        u = User(full_name=full, short_name=short, department=dep, phone=phone)
        u.tags.append(UserTag(uid=uid, tag_type="card"))
        db.add(u)
    for i, num in enumerate(["101", "102", "103", "201", "202", "203", "301", "302", "Лаб-1", "Спортзал"]):
        r = Room(room_number=num, floor=num[0] if num[0].isdigit() else "1")
        r.key_tags.append(KeyTag(uid=f"04F00000000{i:03d}", copy_number=1))
        db.add(r)
    db.commit()
    print("Додано 4 працівники та 10 аудиторій. UID перепусток: 04A1B2C3D4E501..04, брелоків: 04F00000000000..09")
