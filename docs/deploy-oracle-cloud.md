# Розгортання сервера Vahta в Oracle Cloud (Always Free)

Ця інструкція для тих, хто ніколи не налаштовував сервер. Ви створите безкоштовну віртуальну машину
в Oracle Cloud, підключитеся до неї з Windows, і одним скриптом встановите Vahta з HTTPS та паролями.
Термінали ESP32 у будь-якому корпусі з інтернетом зможуть надсилати на неї скани.

Орієнтовний час: 40–60 хвилин.

```
 ESP32 (Wi-Fi) ──https──┐
                        ▼
 Браузер вахтера ──https──►  Oracle Cloud VM (Ubuntu)
 Браузер адміна             ├─ Caddy: HTTPS-сертифікат, паролі, порти 80/443
                            └─ Vahta (FastAPI, uvicorn) на 127.0.0.1:8000 + база SQLite
```

## Зміст

1. [Що знадобиться](#1-що-знадобиться)
2. [Створення віртуальної машини](#2-створення-віртуальної-машини)
3. [Відкриття портів 80 і 443 в Oracle Cloud](#3-відкриття-портів-80-і-443-в-oracle-cloud)
4. [Безкоштовний домен DuckDNS](#4-безкоштовний-домен-duckdns)
5. [Підключення до сервера з Windows](#5-підключення-до-сервера-з-windows)
6. [Встановлення Vahta одним скриптом](#6-встановлення-vahta-одним-скриптом)
7. [Перевірка в браузері](#7-перевірка-в-браузері)
8. [Налаштування терміналів ESP32](#8-налаштування-терміналів-esp32)
9. [Щоденне обслуговування](#9-щоденне-обслуговування)
10. [Якщо щось не працює](#10-якщо-щось-не-працює)
11. [Що робить скрипт (ручне встановлення)](#11-що-робить-скрипт-ручне-встановлення)

---

## 1. Що знадобиться

- Обліковий запис Oracle Cloud (у вас уже є).
- Комп'ютер з Windows 10 або 11. Нічого додатково встановлювати не треба: програма `ssh` уже є
  у Windows (запускається з PowerShell).
- 10 хвилин на реєстрацію безкоштовного домену (крок 4).

> **Про інтерфейс Oracle.** Консоль Oracle Cloud англійською, тому назви кнопок нижче подано
> англійською **жирним**. Oracle іноді переставляє меню; якщо не знаходите пункт, скористайтеся
> пошуком угорі сторінки консолі.

## 2. Створення віртуальної машини

1. Увійдіть на <https://cloud.oracle.com>.
2. Угорі праворуч перевірте **регіон**: має бути ваш *домашній регіон* (Home Region), той, що ви
   обрали під час реєстрації. Безкоштовні машини створюються лише в ньому.
3. Відкрийте меню ☰ (ліворуч угорі) → **Compute** → **Instances** → кнопка **Create instance**.
4. **Name**: `vahta`.
5. **Image and shape** → **Edit**:
   - **Image** → **Change image** → **Ubuntu** → оберіть **Canonical Ubuntu 24.04** (не «Minimal»)
     → **Select image**.
   - **Shape** → **Change shape** → **Ampere** → **VM.Standard.A1.Flex**. Поставте
     **1 OCPU** і **6 GB** пам'яті (для Vahta цього з запасом). Біля форми має бути позначка
     **Always Free-eligible** → **Select shape**.

   > Станом на 2026 рік безкоштовно доступно сумарно 2 OCPU і 12 GB на всі машини Ampere
   > ([офіційна сторінка](https://docs.oracle.com/en-us/iaas/Content/FreeTier/resourceref.htm)).
   > Якщо під час створення з'являється помилка **Out of capacity**, спробуйте інший
   > **Availability domain** (AD-1, AD-2, AD-3) або повторіть пізніше. Запасний варіант:
   > форма **VM.Standard.E2.1.Micro** (AMD, 1 GB пам'яті, теж Always Free). Vahta на ній працює,
   > лише встановлення йде довше.

6. **Networking**:
   - Якщо мережі ще немає, залиште **Create new virtual cloud network** і
     **Create new public subnet**.
   - Переконайтеся, що увімкнено **Automatically assign public IPv4 address**. Без цього до сервера
     не дістатися з інтернету.
7. **Add SSH keys** → **Generate a key pair for me** → натисніть **Download private key** (і за
   бажанням **Download public key**).

   > ⚠️ **Збережіть файл приватного ключа** (`ssh-key-2026-…key`). Це ваш «ключ від сервера».
   > Oracle більше його не покаже. Без нього підключитися до сервера не вийде.

8. **Boot volume** не змінюйте (типово 50 GB, безкоштовно).
9. Натисніть **Create**. За 1–3 хвилини стан зміниться на зелений **Running**.
10. На сторінці машини знайдіть **Public IP address** (наприклад `141.147.12.34`) і запишіть його.

## 3. Відкриття портів 80 і 443 в Oracle Cloud

В Oracle є два «замки» на вході: мережевий брандмауер у хмарі (**Security List**) і брандмауер
усередині Ubuntu. Другий відкриє скрипт (крок 6), а перший відкриваємо вручну тут.

1. На сторінці машини перейдіть на вкладку **Networking** (або блок **Primary VNIC**) і натисніть
   посилання на **Subnet** (назва на кшталт `subnet-2026…`).
2. Вкладка **Security** (або розділ **Security Lists**) → відкрийте
   **Default Security List for vcn-…**.
3. Вкладка **Security rules** → **Ingress Rules** → **Add Ingress Rules**.
4. Заповніть і збережіть (**Add Ingress Rules**):

   | Поле | Значення |
   |---|---|
   | Source Type | CIDR |
   | Source CIDR | `0.0.0.0/0` |
   | IP Protocol | TCP |
   | Destination Port Range | `80,443` |
   | Description | `Vahta HTTP/HTTPS` |

   Правило для порту 22 (SSH) там уже є, не видаляйте його.

> Порт 8000 відкривати **не потрібно**: Vahta слухає лише всередині сервера, а назовні її показує Caddy
> через 80/443.

## 4. Безкоштовний домен DuckDNS

HTTPS-сертифікат видають лише на доменне ім'я, не на голу IP-адресу. Найпростіше взяти
безкоштовний піддомен DuckDNS.

1. Відкрийте <https://www.duckdns.org> і увійдіть через Google, GitHub або інший запропонований спосіб.
2. У полі **sub domain** введіть ім'я, наприклад `vahta-univ`, і натисніть **add domain**.
3. У рядку нового домену в поле **current ip** впишіть **Public IP** вашої машини з кроку 2 і
   натисніть **update ip**.
4. Ваша адреса: `vahta-univ.duckdns.org`. За хвилину-дві вона почне вказувати на сервер.

> Публічна IP-адреса Oracle не змінюється, поки машина існує (навіть після перезавантаження), тож
> оновлювати DuckDNS не треба. Якщо колись створите машину заново, впишіть нову IP так само.
>
> Якщо в університету є власний домен, можна попросити адміністраторів мережі створити запис
> `A` (наприклад `vahta.univ.edu.ua` → IP сервера) і використати його замість DuckDNS.

## 5. Підключення до сервера з Windows

1. Створіть папку `.ssh` у своїй домашній папці і перенесіть туди ключ, назвавши його `vahta.key`.
   Відкрийте **PowerShell** (Пуск → введіть «PowerShell») і виконайте по черзі:

   ```powershell
   mkdir $env:USERPROFILE\.ssh -Force
   move $env:USERPROFILE\Downloads\ssh-key-*.key $env:USERPROFILE\.ssh\vahta.key
   ```

   Якщо ключ збережено не в «Завантаження», вкажіть свій шлях замість
   `$env:USERPROFILE\Downloads\ssh-key-*.key`.

2. Обмежте доступ до файлу ключа (інакше `ssh` відмовиться його використовувати з помилкою
   «UNPROTECTED PRIVATE KEY FILE»):

   ```powershell
   icacls $env:USERPROFILE\.ssh\vahta.key /inheritance:r
   icacls $env:USERPROFILE\.ssh\vahta.key /grant:r "$($env:USERNAME):R"
   ```

3. Підключіться (замініть IP на свій). Користувач в образах Ubuntu від Oracle завжди `ubuntu`:

   ```powershell
   ssh -i $env:USERPROFILE\.ssh\vahta.key ubuntu@141.147.12.34
   ```

   На питання `Are you sure you want to continue connecting (yes/no)?` введіть `yes`.
   Коли побачите рядок на кшталт `ubuntu@vahta:~$`, ви на сервері. Усі команди з кроку 6 вводьте тут.

> Вставити текст у вікно PowerShell: клацніть **правою кнопкою миші**. Вийти з сервера: `exit`.

## 6. Встановлення Vahta одним скриптом

На сервері (після `ssh`) виконайте дві команди:

```bash
curl -fsSL https://raw.githubusercontent.com/wasilews2009/vahta/main/deploy/install.sh -o install.sh
sudo bash install.sh
```

Скрипт поставить кілька запитань:

| Питання | Що відповісти |
|---|---|
| **Домен** | ваш домен з кроку 4, наприклад `vahta-univ.duckdns.org` |
| **Пароль адміністратора** (логін `admin`) | придумайте надійний пароль, мінімум 8 символів, без пробілів і лапок, або натисніть Enter, і скрипт згенерує його сам |
| **Пароль табло вахтера** (логін `vahter`) | так само |

Під час введення пароля символи не відображаються. Це нормально.

Далі скрипт сам (5–10 хвилин):

- встановить часовий пояс Києва (від нього залежить, коли ключі стають «простроченими» після кінця дня);
- встановить Python, Git і веб-сервер Caddy;
- завантажить Vahta з GitHub і встановить залежності;
- створить сервіс `vahta`, який запускається сам після перезавантаження сервера;
- налаштує HTTPS (сертифікат Let's Encrypt оновлюється автоматично) і паролі на вхід;
- відкриє порти 80 і 443 у брандмауері Ubuntu;
- увімкне щоденну резервну копію бази о 22:30;
- згенерує секретний ключ для терміналів ESP32 (`DEVICE_KEY`).

Наприкінці ви побачите блок **«Vahta встановлено!»** з адресами, логінами, паролями і рядками для
прошивки. **Перепишіть або сфотографуйте його.** Показати ці дані ще раз будь-коли:

```bash
sudo cat /etc/vahta/credentials.txt
```

> Стандартного входу `admin` / `admin` на сервері немає: скрипт не дозволить його залишити.

## 7. Перевірка в браузері

1. Відкрийте `https://vahta-univ.duckdns.org/` (ваш домен). Перше відкриття може тривати до хвилини,
   поки Caddy отримує сертифікат.
2. Браузер попросить логін і пароль: `vahter` і пароль табло. Відкриється табло вахтера.
3. Адмін-панель: `https://vahta-univ.duckdns.org/admin`. Вхід знадобиться **двічі** з тими самими
   даними `admin` і пароль адміністратора: спершу у вікні браузера, потім у формі самої адмін-панелі.
4. В адмін-панелі додайте працівників, аудиторії та зареєструйте мітки, як і на локальному сервері.

> Чому два різні логіни: табло вахтера раніше було відкритим, бо працювало лише в локальній мережі.
> В інтернеті його мав би змогу відкрити будь-хто, тому Caddy закриває паролем усе, крім адреси,
> на яку надсилають скани термінали (вона захищена ключем `DEVICE_KEY`).

## 8. Налаштування терміналів ESP32

1. Відкрийте `firmware/vahta_terminal/config.h` (якщо його немає, скопіюйте з `config.example.h`).
2. Вкажіть рядки з підсумку скрипта:

   ```cpp
   #define WIFI_SSID        "UNIVERSITY-STAFF"            // Wi-Fi з виходом в інтернет
   #define WIFI_PASSWORD    "пароль Wi-Fi"
   #define SERVER_URL       "https://vahta-univ.duckdns.org"  // без слеша в кінці, без :8000
   #define DEVICE_KEY       "ключ із /etc/vahta/credentials.txt"
   #define DEVICE_ID        "vahta-1"                     // для кожного термінала свій
   ```

3. Залийте прошивку через Arduino IDE (як описано в [README](../README.md#прошивка-термінала)).
4. Перевірте: на табло вахтера в списку терміналів з'явиться `vahta-1` зі статусом «онлайн», а
   перепустка, прикладена до зчитувача, покаже ПІБ на екрані термінала.

Що варто знати:

- Wi-Fi, до якого підключено ESP32, має випускати пристрої в інтернет на порт 443. У деяких
  університетських мережах це закрито для невідомих пристроїв. Тоді попросіть адміністраторів
  мережі дозволити доступ для MAC-адреси термінала (її видно в Serial Monitor) або використайте
  окрему мережу.
- З'єднання зашифроване (HTTPS), але сертифікат сервера прошивка не перевіряє. Ключ `DEVICE_KEY`
  все одно не видно стороннім у мережі.
- Через шифрування відповідь на скан приходить трохи повільніше, ніж з локального сервера
  (зазвичай до 1–2 секунд).
- Якщо змінили `DEVICE_KEY` (див. розділ 9), перепрошийте всі термінали новим ключем.

## 9. Щоденне обслуговування

Усі команди виконуються на сервері після `ssh` (крок 5).

| Що потрібно | Команда |
|---|---|
| Оновити Vahta до нової версії з GitHub | `sudo bash install.sh` (на всі питання Enter: дані й паролі збережуться) |
| Змінити паролі | `sudo bash install.sh` і ввести нові паролі |
| Згенерувати новий ключ терміналів | `sudo bash install.sh --new-device-key` |
| Подивитися логіни, паролі, ключ | `sudo cat /etc/vahta/credentials.txt` |
| Чи працює сервер | `systemctl status vahta` (вихід: клавіша `q`) |
| Журнал помилок сервера | `sudo journalctl -u vahta -n 100` |
| Перезапустити сервер | `sudo systemctl restart vahta` |
| Список резервних копій | `ls -lh /var/backups/vahta` |
| Зробити резервну копію зараз | `sudo systemctl start vahta-backup` |

Інші налаштування (тривалість сесії, кінець робочого дня тощо, див. таблицю в README) лежать у файлі
`/etc/vahta/vahta.env`. Змінити: `sudo nano /etc/vahta/vahta.env`, зберегти (`Ctrl+O`, Enter,
`Ctrl+X`), потім `sudo systemctl restart vahta`. Повторний запуск скрипта ці значення зберігає.

**Копія бази на свій комп'ютер.** Резервні копії лежать на тому ж сервері, тож раз на тиждень
варто забирати їх собі. У PowerShell на Windows (не на сервері):

```powershell
mkdir C:\vahta-backup -Force
cmd /c "ssh -i %USERPROFILE%\.ssh\vahta.key ubuntu@141.147.12.34 sudo tar czf - -C /var/backups vahta > C:\vahta-backup\vahta-backup.tgz"
```

(Саме через `cmd /c`: звичайне перенаправлення `>` у PowerShell псує двійкові файли.) Архів
`.tgz` відкривається 7-Zip або командою `tar -xzf` у PowerShell.

**Безкоштовні машини Oracle можуть «забрати».** Oracle залишає за собою право зупиняти
безкоштовні машини, які тиждень майже не навантажені (процесор, мережа і пам'ять нижче 20 %).
Vahta споживає дуже мало, тож формально під це підпадає. Що з цим робити:

- Найнадійніше: перевести обліковий запис на **Pay As You Go** (Billing → Upgrade). Ресурси в межах
  Always Free лишаються безкоштовними, а правило про простій до таких облікових записів не
  застосовується. Знадобиться банківська картка. Не створюйте нічого понад безкоштовні ліміти,
  щоб не з'явилися рахунки.
- У будь-якому разі регулярно забирайте резервні копії (див. вище), щоб у разі втрати машини
  відновитися за пів години.

## 10. Якщо щось не працює

**`ssh`: `Connection timed out`.** Перевірте IP-адресу і що машина в стані **Running**. Правило для
порту 22 у Security List має бути на місці.

**`ssh`: `Permission denied (publickey)`.** Невірний ключ або користувач. Користувач має бути
`ubuntu`, ключ — той, що завантажили при створенні машини.

**`ssh`: `UNPROTECTED PRIVATE KEY FILE`.** Повторіть дві команди `icacls` з кроку 5.

**Сайт не відкривається, а `systemctl status vahta` показує `active (running)`.**
- Чи додано правило для портів 80 і 443 у Security List (крок 3)?
- Чи вказує домен на правильну IP? У PowerShell: `nslookup vahta-univ.duckdns.org`.
- Журнал Caddy: `sudo journalctl -u caddy -n 50`. Рядки з `challenge failed` або `timeout` майже
  завжди означають, що порт 80 закритий у Security List або домен вказує не туди. Виправте і
  виконайте `sudo systemctl restart caddy`.

**`systemctl status vahta` показує `failed`.** Подивіться `sudo journalctl -u vahta -n 50` і
надішліть останні рядки розробнику.

**Термінал пише «Невірний ключ термінала».** `DEVICE_KEY` у `config.h` не збігається з ключем
у `/etc/vahta/credentials.txt`.

**Термінал не виходить на зв'язок.** Відкрийте Serial Monitor (115200): чи підключився Wi-Fi, і чи
є в мережі інтернет. Адреса в `SERVER_URL` має починатися з `https://` і не містити `:8000`.

**Забули пароль.** Зайдіть на сервер і виконайте `sudo cat /etc/vahta/credentials.txt` або задайте
новий через `sudo bash install.sh`.

## 11. Що робить скрипт (ручне встановлення)

Цей розділ для тих, хто хоче зрозуміти скрипт [`deploy/install.sh`](../deploy/install.sh) або
встановити все самостійно. Якщо скрипт відпрацював без помилок, його можна пропустити.

```bash
# Часовий пояс і пакети
sudo timedatectl set-timezone Europe/Kyiv
sudo apt update
sudo apt install -y git python3 python3-venv sqlite3 curl debian-keyring debian-archive-keyring apt-transport-https

# Caddy з офіційного репозиторію (https://caddyserver.com/docs/install)
curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' | sudo gpg --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' | sudo tee /etc/apt/sources.list.d/caddy-stable.list
sudo chmod o+r /usr/share/keyrings/caddy-stable-archive-keyring.gpg /etc/apt/sources.list.d/caddy-stable.list
sudo apt update && sudo apt install -y caddy

# Користувач, код, Python-оточення
sudo useradd --system --home /var/lib/vahta --shell /usr/sbin/nologin vahta
sudo install -d -o vahta -g vahta /var/lib/vahta /var/backups/vahta
sudo git clone --depth 1 https://github.com/wasilews2009/vahta.git /opt/vahta
sudo python3 -m venv /opt/vahta-venv
sudo /opt/vahta-venv/bin/pip install -r /opt/vahta/server/requirements.txt
```

Файл налаштувань `/etc/vahta/vahta.env` (права `640`, власник `root:vahta`):

```ini
VAHTA_DATABASE_URL=sqlite:////var/lib/vahta/vahta.db
VAHTA_DEVICE_KEYS=довгий-випадковий-ключ
VAHTA_ADMIN_USER=admin
VAHTA_ADMIN_PASSWORD=надійний-пароль
```

Сервіс `/etc/systemd/system/vahta.service`:

```ini
[Unit]
Description=Vahta
After=network-online.target

[Service]
User=vahta
WorkingDirectory=/opt/vahta/server
EnvironmentFile=/etc/vahta/vahta.env
ExecStart=/opt/vahta-venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000 --proxy-headers
Restart=always

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload && sudo systemctl enable --now vahta
```

Caddy `/etc/caddy/Caddyfile` (хеші паролів отримати командою `caddy hash-password`):

```
vahta-univ.duckdns.org {
	@protected not path /api/scan /api/health
	basic_auth @protected {
		vahter $2a$14$...хеш-пароля-вахтера...
		admin  $2a$14$...хеш-пароля-адміністратора...
	}
	reverse_proxy 127.0.0.1:8000
}
```

Пароль `admin` у Caddyfile має збігатися з `VAHTA_ADMIN_PASSWORD`, бо адмін-панель надсилає ті самі
дані і Caddy, і серверу. Після зміни: `sudo systemctl restart caddy`.

Брандмауер Ubuntu в образах Oracle (правила `iptables`; наприкінці ланцюжка `INPUT` стоїть
`REJECT`, тому дозволи треба вставити **перед** ним):

```bash
sudo iptables -L INPUT --line-numbers      # знайдіть номер рядка з REJECT, наприклад 5
sudo iptables -I INPUT 5 -p tcp -m state --state NEW --dport 80 -j ACCEPT
sudo iptables -I INPUT 5 -p tcp -m state --state NEW --dport 443 -j ACCEPT
sudo netfilter-persistent save             # щоб правила пережили перезавантаження
```

Щоденна резервна копія: systemd-таймер `vahta-backup.timer` о 22:30 запускає
`python backup.py /var/backups/vahta` (зберігаються 30 останніх копій).
