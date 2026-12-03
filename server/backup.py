"""Резервна копія SQLite-бази (п. 6 ТЗ). Безпечно працює під час роботи сервера (WAL).

    python backup.py /mnt/backup/vahta        # зберігає vahta_YYYYMMDD_HHMM.db, тримає 30 останніх

Запуск щодня: Планувальник завдань Windows або cron: `0 22 * * * cd /opt/vahta/server && python backup.py /mnt/backup`.
"""
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

from app.config import settings

KEEP = 30

if not settings.database_url.startswith("sqlite:///"):
    sys.exit("Для PostgreSQL використовуйте pg_dump")

src = settings.database_url.removeprefix("sqlite:///")
dest_dir = Path(sys.argv[1] if len(sys.argv) > 1 else "backups")
dest_dir.mkdir(parents=True, exist_ok=True)
dest = dest_dir / f"vahta_{datetime.now():%Y%m%d_%H%M}.db"

with sqlite3.connect(src) as s, sqlite3.connect(dest) as d:
    s.backup(d)
print(f"Збережено {dest}")

for old in sorted(dest_dir.glob("vahta_*.db"))[:-KEEP]:
    old.unlink()
