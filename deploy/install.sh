#!/usr/bin/env bash
# Vahta — автоматичне встановлення сервера на Ubuntu 22.04 / 24.04 (Oracle Cloud та інші VPS).
#
# Використання (на сервері):
#   curl -fsSL https://raw.githubusercontent.com/wasilews2009/vahta/main/deploy/install.sh -o install.sh
#   sudo bash install.sh
#
# Скрипт можна запускати повторно: він оновить код до останньої версії, збереже базу даних
# і наявні паролі (якщо не ввести нові) та перезапустить сервіс.
#
# Необов'язкові параметри (інакше скрипт спитає сам):
#   --domain vahta-univ.duckdns.org   доменне ім'я для HTTPS ("-" — без домену, лише HTTP)
#   --admin-password ПАРОЛЬ           новий пароль адміністратора (логін admin)
#   --vahter-password ПАРОЛЬ          новий пароль для табло вахтера (логін vahter)
#   --new-device-key                  згенерувати новий ключ терміналів (DEVICE_KEY)
#   --yes                             нічого не питати (паролі, яких немає, згенеруються)

set -euo pipefail

REPO_URL="${VAHTA_REPO_URL:-https://github.com/wasilews2009/vahta.git}"
BRANCH="${VAHTA_BRANCH:-main}"
TIMEZONE="${VAHTA_TIMEZONE:-Europe/Kyiv}"

APP_DIR=/opt/vahta
VENV_DIR=/opt/vahta-venv
DATA_DIR=/var/lib/vahta
BACKUP_DIR=/var/backups/vahta
CONF_DIR=/etc/vahta
ENV_FILE=$CONF_DIR/vahta.env
CRED_FILE=$CONF_DIR/credentials.txt
SERVICE_USER=vahta

DOMAIN="" ; ADMIN_PASSWORD="" ; VAHTER_PASSWORD="" ; NEW_DEVICE_KEY=0 ; ASSUME_YES=0

say()  { printf '\n\033[1;32m==> %s\033[0m\n' "$*"; }
warn() { printf '\033[1;33m[!] %s\033[0m\n' "$*"; }
die()  { printf '\033[1;31m[помилка] %s\033[0m\n' "$*" >&2; exit 1; }

while [[ $# -gt 0 ]]; do
  case "$1" in
    --domain)          DOMAIN="${2:-}"; shift 2 ;;
    --admin-password)  ADMIN_PASSWORD="${2:-}"; shift 2 ;;
    --vahter-password) VAHTER_PASSWORD="${2:-}"; shift 2 ;;
    --new-device-key)  NEW_DEVICE_KEY=1; shift ;;
    --yes|-y)          ASSUME_YES=1; shift ;;
    -h|--help)         sed -n '2,17p' "$0"; exit 0 ;;
    *) die "Невідомий параметр: $1 (див. --help)" ;;
  esac
done

[[ $EUID -eq 0 ]] || die "Запустіть через sudo:  sudo bash install.sh"
command -v apt-get >/dev/null || die "Скрипт розрахований на Ubuntu/Debian (apt)."

gen_secret() { python3 -c 'import secrets; print(secrets.token_urlsafe(18))'; }

# Читає значення з наявного файлу налаштувань (для повторного запуску)
env_get() { [[ -f $ENV_FILE ]] && sed -n "s/^$1=//p" "$ENV_FILE" | tail -n1 || true; }
cred_get() { [[ -f $CRED_FILE ]] && sed -n "s/^$1=//p" "$CRED_FILE" | tail -n1 || true; }

ask() {  # ask "Питання" "значення за замовчуванням" -> echo відповідь
  local prompt=$1 def=${2:-} ans
  if [[ $ASSUME_YES -eq 1 || ! -t 0 ]]; then echo "$def"; return; fi
  if [[ -n $def ]]; then read -r -p "$prompt [$def]: " ans; else read -r -p "$prompt: " ans; fi
  echo "${ans:-$def}"
}

ask_password() {  # ask_password "Що" "наявне значення" -> echo пароль
  local what=$1 current=$2 ans
  if [[ $ASSUME_YES -eq 1 || ! -t 0 ]]; then echo "${current:-$(gen_secret)}"; return; fi
  if [[ -n $current ]]; then
    read -r -s -p "Новий пароль для $what (Enter — залишити поточний): " ans; echo >&2
    echo "${ans:-$current}"
  else
    read -r -s -p "Пароль для $what (Enter — згенерувати автоматично): " ans; echo >&2
    echo "${ans:-$(gen_secret)}"
  fi
}

# ---------------------------------------------------------------- 1. Параметри
say "Vahta: встановлення / оновлення сервера"

OLD_DOMAIN=$(cred_get DOMAIN)
OLD_ADMIN=$(env_get VAHTA_ADMIN_PASSWORD)
OLD_VAHTER=$(cred_get VAHTER_PASSWORD)
OLD_DEVKEY=$(env_get VAHTA_DEVICE_KEYS)

if [[ -z $DOMAIN ]]; then
  echo "Вкажіть доменне ім'я сервера (наприклад vahta-univ.duckdns.org)."
  echo "Без домену HTTPS неможливий — введіть \"-\", щоб працювати лише по HTTP (тільки для перевірки)."
  DOMAIN=$(ask "Домен" "${OLD_DOMAIN:--}")
fi
DOMAIN=${DOMAIN#http://}; DOMAIN=${DOMAIN#https://}; DOMAIN=${DOMAIN%%/*}
[[ -z $DOMAIN ]] && DOMAIN="-"

[[ -z $ADMIN_PASSWORD ]]  && ADMIN_PASSWORD=$(ask_password "адміністратора (логін admin)" "$OLD_ADMIN")
[[ -z $VAHTER_PASSWORD ]] && VAHTER_PASSWORD=$(ask_password "табло вахтера (логін vahter)" "$OLD_VAHTER")
[[ $ADMIN_PASSWORD == admin ]] && die "Пароль admin/admin заборонений для сервера в інтернеті. Вкажіть інший."
for p in "$ADMIN_PASSWORD" "$VAHTER_PASSWORD"; do
  [[ ${#p} -ge 8 ]] || die "Пароль має бути не коротший за 8 символів."
  [[ $p != *[[:space:]]* && $p != *'"'* && $p != *"'"* && $p != *'\'* ]] || die "Пароль не повинен містити пробілів, лапок і зворотного слеша."
done

if [[ $NEW_DEVICE_KEY -eq 1 || -z $OLD_DEVKEY || $OLD_DEVKEY == change-me-device-key ]]; then
  DEVICE_KEY=$(gen_secret)
else
  DEVICE_KEY=$OLD_DEVKEY
fi

# ---------------------------------------------------------------- 2. Система
say "Часовий пояс: $TIMEZONE (від нього залежить «кінець робочого дня»)"
timedatectl set-timezone "$TIMEZONE" 2>/dev/null || ln -sf "/usr/share/zoneinfo/$TIMEZONE" /etc/localtime

say "Встановлення системних пакетів"
export DEBIAN_FRONTEND=noninteractive
apt-get update -q
apt-get install -y -q git python3 python3-venv python3-pip sqlite3 curl ca-certificates gnupg \
  debian-keyring debian-archive-keyring apt-transport-https iptables

PYVER=$(python3 -c 'import sys; print(sys.version_info >= (3, 10))')
[[ $PYVER == True ]] || die "Потрібен Python 3.10 або новіший (оберіть образ Ubuntu 22.04 чи 24.04)."

if ! command -v caddy >/dev/null; then
  say "Встановлення Caddy (веб-сервер з автоматичним HTTPS)"
  curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' \
    | gpg --batch --yes --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
  curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' \
    > /etc/apt/sources.list.d/caddy-stable.list
  chmod o+r /usr/share/keyrings/caddy-stable-archive-keyring.gpg /etc/apt/sources.list.d/caddy-stable.list
  apt-get update -q
  apt-get install -y -q caddy
fi

# ---------------------------------------------------------------- 3. Код і Python
say "Користувач сервісу і каталоги"
id -u "$SERVICE_USER" >/dev/null 2>&1 || useradd --system --home "$DATA_DIR" --shell /usr/sbin/nologin "$SERVICE_USER"
install -d -o "$SERVICE_USER" -g "$SERVICE_USER" -m 750 "$DATA_DIR" "$BACKUP_DIR"
install -d -o root -g "$SERVICE_USER" -m 750 "$CONF_DIR"

say "Завантаження коду Vahta ($BRANCH)"
if [[ -d $APP_DIR/.git ]]; then
  git -C "$APP_DIR" fetch --depth 1 origin "$BRANCH"
  git -C "$APP_DIR" reset --hard FETCH_HEAD
else
  rm -rf "$APP_DIR"
  git clone --depth 1 --branch "$BRANCH" "$REPO_URL" "$APP_DIR"
fi
git -C "$APP_DIR" log -1 --format='Версія: %h від %cd' --date=short

say "Віртуальне оточення Python і залежності"
[[ -x $VENV_DIR/bin/python ]] || python3 -m venv "$VENV_DIR"
"$VENV_DIR/bin/pip" install -q --upgrade pip
"$VENV_DIR/bin/pip" install -q -r "$APP_DIR/server/requirements.txt"

# ---------------------------------------------------------------- 4. Налаштування
say "Файл налаштувань $ENV_FILE"
umask 027
cat > "$ENV_FILE" <<EOF
# Налаштування Vahta. Після зміни: sudo systemctl restart vahta
VAHTA_DATABASE_URL=sqlite:///$DATA_DIR/vahta.db
VAHTA_DEVICE_KEYS=$DEVICE_KEY
VAHTA_ADMIN_USER=admin
VAHTA_ADMIN_PASSWORD=$ADMIN_PASSWORD
VAHTA_SESSION_SECONDS=$(env_get VAHTA_SESSION_SECONDS | grep . || echo 15)
VAHTA_OVERDUE_HOURS=$(env_get VAHTA_OVERDUE_HOURS | grep . || echo 6)
VAHTA_WORKDAY_END_HOUR=$(env_get VAHTA_WORKDAY_END_HOUR | grep . || echo 21)
VAHTA_VOID_WINDOW_MINUTES=$(env_get VAHTA_VOID_WINDOW_MINUTES | grep . || echo 5)
EOF
chown root:"$SERVICE_USER" "$ENV_FILE"; chmod 640 "$ENV_FILE"

cat > "$CRED_FILE" <<EOF
DOMAIN=$DOMAIN
ADMIN_USER=admin
ADMIN_PASSWORD=$ADMIN_PASSWORD
VAHTER_USER=vahter
VAHTER_PASSWORD=$VAHTER_PASSWORD
DEVICE_KEY=$DEVICE_KEY
EOF
chown root:root "$CRED_FILE"; chmod 600 "$CRED_FILE"
umask 022

# ---------------------------------------------------------------- 5. Сервіс systemd
say "Сервіс systemd «vahta»"
cat > /etc/systemd/system/vahta.service <<EOF
[Unit]
Description=Vahta — NFC-облік ключів (FastAPI)
After=network-online.target
Wants=network-online.target

[Service]
User=$SERVICE_USER
Group=$SERVICE_USER
WorkingDirectory=$APP_DIR/server
EnvironmentFile=$ENV_FILE
ExecStart=$VENV_DIR/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000 --proxy-headers --forwarded-allow-ips 127.0.0.1
Restart=always
RestartSec=3
NoNewPrivileges=true
ProtectSystem=full
PrivateTmp=true

[Install]
WantedBy=multi-user.target
EOF

cat > /etc/systemd/system/vahta-backup.service <<EOF
[Unit]
Description=Vahta — резервна копія бази даних

[Service]
Type=oneshot
User=$SERVICE_USER
WorkingDirectory=$APP_DIR/server
EnvironmentFile=$ENV_FILE
ExecStart=$VENV_DIR/bin/python backup.py $BACKUP_DIR
EOF

cat > /etc/systemd/system/vahta-backup.timer <<EOF
[Unit]
Description=Vahta — щоденна резервна копія о 22:30

[Timer]
OnCalendar=*-*-* 22:30:00
Persistent=true

[Install]
WantedBy=timers.target
EOF

systemctl daemon-reload
systemctl enable --now vahta-backup.timer >/dev/null
systemctl enable vahta >/dev/null
systemctl restart vahta

# ---------------------------------------------------------------- 6. Caddy (HTTPS + паролі)
say "Налаштування Caddy"
ADMIN_HASH=$(caddy hash-password --plaintext "$ADMIN_PASSWORD")
VAHTER_HASH=$(caddy hash-password --plaintext "$VAHTER_PASSWORD")
if [[ $DOMAIN == "-" ]]; then SITE=":80"; else SITE="$DOMAIN"; fi

cat > /etc/caddy/Caddyfile <<EOF
# Згенеровано deploy/install.sh. Перезапустіть скрипт замість ручного редагування.
$SITE {
	encode gzip

	# Терміналам ESP32 пароль не потрібен: /api/scan захищено ключем X-Device-Key.
	# Усе інше (табло, адмін-панель, API) — лише після входу.
	@protected not path /api/scan /api/health
	basic_auth @protected {
		vahter $VAHTER_HASH
		admin $ADMIN_HASH
	}

	reverse_proxy 127.0.0.1:8000
}
EOF
caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile >/dev/null
systemctl enable caddy >/dev/null
systemctl restart caddy

# ---------------------------------------------------------------- 7. Брандмауер ОС
say "Відкриття портів 80 і 443 у брандмауері сервера"
open_port() {
  local port=$1 pos
  iptables -C INPUT -p tcp -m state --state NEW --dport "$port" -j ACCEPT 2>/dev/null && return
  # В образах Oracle наприкінці INPUT стоїть правило REJECT — вставляємо дозвіл перед ним
  pos=$(iptables -L INPUT --line-numbers -n | awk '$2=="REJECT"{print $1; exit}')
  if [[ -n $pos ]]; then
    iptables -I INPUT "$pos" -p tcp -m state --state NEW --dport "$port" -j ACCEPT
  else
    iptables -A INPUT -p tcp -m state --state NEW --dport "$port" -j ACCEPT
  fi
}
open_port 80
open_port 443
if command -v netfilter-persistent >/dev/null; then
  netfilter-persistent save >/dev/null 2>&1 || warn "Не вдалося зберегти правила iptables"
else
  apt-get install -y -q iptables-persistent >/dev/null 2>&1 && netfilter-persistent save >/dev/null 2>&1 || \
    warn "Правила iptables не збережено — після перезавантаження виконайте скрипт ще раз"
fi
if command -v ufw >/dev/null && ufw status 2>/dev/null | grep -q "Status: active"; then
  ufw allow 80/tcp >/dev/null; ufw allow 443/tcp >/dev/null
fi

# ---------------------------------------------------------------- 8. Перевірка
say "Перевірка"
ok=0
for _ in $(seq 1 20); do
  if curl -fsS http://127.0.0.1:8000/api/health >/dev/null 2>&1; then ok=1; break; fi
  sleep 1
done
if [[ $ok -eq 1 ]]; then
  echo "Сервер Vahta працює."
else
  warn "Сервер не відповідає. Подивіться журнал:  sudo journalctl -u vahta -n 50"
fi

if [[ $DOMAIN == "-" ]]; then
  PUBLIC_IP=$(curl -fsS --max-time 5 https://ifconfig.me 2>/dev/null || echo "IP-сервера")
  BASE="http://$PUBLIC_IP"
else
  BASE="https://$DOMAIN"
fi

cat <<EOF

==================================================================
  Vahta встановлено!

  Табло вахтера:   $BASE/
                   логін: vahter   пароль: $VAHTER_PASSWORD
  Адмін-панель:    $BASE/admin
                   логін: admin    пароль: $ADMIN_PASSWORD
                   (у браузері вхід знадобиться двічі: спершу вікно
                    браузера, потім форма адмін-панелі — ті самі дані)

  Для прошивки ESP32 (файл config.h):
    #define SERVER_URL  "$BASE"
    #define DEVICE_KEY  "$DEVICE_KEY"

  Ці дані збережено у файлі $CRED_FILE
  (показати ще раз:  sudo cat $CRED_FILE)
==================================================================
EOF
if [[ $DOMAIN == "-" ]]; then
  warn "Працюєте без HTTPS: паролі передаються незашифрованими. Підключіть домен якнайшвидше."
else
  echo "Перший вхід за HTTPS може зайняти до хвилини: Caddy отримує сертифікат Let's Encrypt."
  echo "Якщо сертифікат не отримано:  sudo journalctl -u caddy -n 50"
fi
