# Vahta — NFC-система обліку та видачі ключів

Автоматизований облік ключів від аудиторій на посту вахти: термінал на ESP32 + PN532 зчитує
перепустки працівників і брелоки ключів, сервер на FastAPI веде журнал, вахтер бачить усе на веб-табло
в реальному часі й може працювати вручну, якщо перепустку забули або термінал недоступний.

```
firmware/vahta_terminal/   прошивка ESP32 (Arduino): PN532 SPI, OLED SH1106, зумер, LED
server/app/                сервер FastAPI, БД, WebSocket, веб-табло та адмін-панель
server/tests/              тести сценаріїв ТЗ (pytest)
```

## Швидкий старт сервера

```bash
cd server
python -m venv .venv && . .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python seed_demo.py                               # необов'язково: демо-дані
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

- Табло вахтера: http://localhost:8000/
- Адмін-панель: http://localhost:8000/admin (за замовчуванням `admin` / `admin` — **змініть**)
- Документація API (Swagger): http://localhost:8000/docs

Перевірити без «заліза» можна імітатором термінала:

```bash
python simulate_terminal.py 04A1B2C3D4E501 04F00000000000   # перепустка, потім брелок 101
```

### Сервер в інтернеті (Oracle Cloud)

Покрокова інструкція для початківців: [docs/deploy-oracle-cloud.md](docs/deploy-oracle-cloud.md).
Скрипт [`deploy/install.sh`](deploy/install.sh) встановлює все на Ubuntu автоматично: systemd-сервіс,
HTTPS через Caddy, паролі на табло й адмін-панель, брандмауер, щоденні резервні копії.

### Налаштування (змінні оточення)

| Змінна | За замовчуванням | Призначення |
|---|---|---|
| `VAHTA_DATABASE_URL` | `sqlite:///./vahta.db` | SQLite (WAL) для пілоту або `postgresql+psycopg://…` |
| `VAHTA_DEVICE_KEYS` | `change-me-device-key` | Токени терміналів (`X-Device-Key`), через кому |
| `VAHTA_ADMIN_USER` / `VAHTA_ADMIN_PASSWORD` | `admin` / `admin` | Вхід до адмін-панелі |
| `VAHTA_SESSION_SECONDS` | `15` | Сесія очікування ключа після перепустки |
| `VAHTA_OVERDUE_HOURS` | `6` | Після скількох годин видача підсвічується червоним |
| `VAHTA_WORKDAY_END_HOUR` | `21` | Кінець робочого дня — неповернуті ключі стають червоними |
| `VAHTA_VOID_WINDOW_MINUTES` | `5` | Вікно «Скасувати помилкову видачу» |

### Резервне копіювання

```bash
python backup.py D:\backup\vahta     # копія БД, зберігаються 30 останніх
```

Запускайте щодня через Планувальник завдань Windows або cron.

### Тести

```bash
cd server && pytest -q
```

## Прошивка термінала

1. Arduino IDE 2.x → плата **ESP32 Dev Module** (пакет `esp32` від Espressif).
2. Бібліотеки: **Adafruit PN532**, **U8g2**, **ArduinoJson** (7.x).
3. Скопіюйте `firmware/vahta_terminal/config.example.h` → `config.h`, вкажіть Wi-Fi, адресу сервера,
   `DEVICE_KEY` (той самий, що у `VAHTA_DEVICE_KEYS`) і `DEVICE_ID`.
4. DIP-перемикачі PN532: 1-OFF, 2-ON (SPI). Пінаут — у шапці скетча, в п. 2.2 ТЗ і на схемі нижче.

   ![Схема підключення термінала](docs/img/wiring.png)

   Векторна версія: [docs/img/wiring.svg](docs/img/wiring.svg).

Термінал — «тонкий клієнт»: надсилає UID на `POST /api/scan` і показує відповідь `{status, line1, line2}`.
Повторне зчитування тієї ж мітки ігнорується 2,5 с; Wi-Fi перепідключається автоматично; при втраті
зв'язку з сервером на екрані з'являється попередження.

## Як працює сканування

| Що приклали | Стан | Відповідь термінала |
|---|---|---|
| Перепустку | — | `wait_key`: ПІБ, «Прикладіть ключ», відкривається сесія 15 с |
| Брелок | ключ на руках | `returned`: «ПОВЕРНУТО • Ауд. N» (перепустка не потрібна) |
| Брелок | є сесія | `issued`: «ВИДАНО • Ауд. N», сесія продовжується ще на 15 с (мультивидача) |
| Брелок | немає сесії | `need_user`: «Спочатку прикладіть перепустку» |
| Невідому мітку | — | `unknown`: UID на екрані, автопідстановка в адмін-панелі |
| Заблоковану мітку | — | `blocked` |

Ручні видачі/повернення пишуться в ту саму таблицю `key_logs` (`is_manual`, `is_manual_return`), тож
ключ, виданий вручну, закривається через NFC і навпаки. Подвійну видачу блокує частковий унікальний
індекс `key_logs(key_tag_id) WHERE returned_at IS NULL AND is_void = false`.

## REST API

| Метод | Шлях | Доступ |
|---|---|---|
| POST | `/api/scan` | термінал (`X-Device-Key`) |
| GET | `/api/health` | термінал (`X-Device-Id` — для онлайн-статусу) |
| WS | `/ws/dashboard` | табло: `wait_key`, `issued`, `returned`, `voided`, `unknown_tag`, `blocked_tag` |
| GET | `/api/keys/active` | табло |
| POST | `/api/keys/manual-issue`, `/api/keys/manual-return`, `/api/keys/{id}/void` | табло |
| GET | `/api/rooms/status`, `/api/devices` | табло |
| GET | `/api/logs`, `/api/logs/export?format=xlsx\|csv` | табло |
| GET | `/api/users`, `/api/rooms` | табло (пошук `?q=`) |
| POST/PATCH/DELETE | `/api/users`, `/api/rooms` | адміністратор (HTTP Basic) |
| POST | `/api/tags/user`, `/api/tags/key`; PATCH `/api/tags/{uid}/deactivate` | адміністратор |
| GET | `/api/devices/{id}/last-unknown`, `/api/tags` | адміністратор |

## Стан реалізації

Етап 2 ТЗ (розробка ПЗ) — перша ітерація:

- [x] Структура БД (п. 3.1), SQLite WAL / PostgreSQL
- [x] Логіка сканування: сесії, мультивидача, повернення без перепустки, невідомі/заблоковані мітки
- [x] REST API та WebSocket (п. 3.2)
- [x] Табло вахтера: «Зараз на руках», «Сітка аудиторій», «Журнал історії», ручний режим, скасування за 5 хв
- [x] Адмін-панель: працівники, аудиторії, реєстрація міток з автопідстановкою UID, блокування
- [x] Експорт журналу .xlsx / .csv, резервне копіювання
- [x] Прошивка ESP32 (не перевірена на реальному «залізі»)
- [ ] Tailwind CSS (зараз — власний CSS без збірки, без CDN)
- [ ] Обмеження доступу до табло вахтера (зараз відкрите в локальній мережі)
- [ ] Аудит дій адміністратора, міграції БД (Alembic), служба Windows для автозапуску
