// Скопіюйте цей файл у config.h і заповніть під свою мережу.
// config.h не потрапляє в git (див. .gitignore).
#pragma once

#define WIFI_SSID        "UNIVERSITY-STAFF"
#define WIFI_PASSWORD    "password"

// Адреса сервера Vahta (без завершального слеша):
//   локальний сервер:      "http://192.168.1.10:8000"
//   сервер в інтернеті:    "https://vahta-univ.duckdns.org"  (див. docs/deploy-oracle-cloud.md)
// Для https:// з'єднання шифрується, але сертифікат сервера термінал не перевіряє.
#define SERVER_URL       "http://192.168.1.10:8000"
// Має збігатися з одним зі значень VAHTA_DEVICE_KEYS на сервері
#define DEVICE_KEY       "change-me-device-key"
// Унікальний ідентифікатор цього термінала (видно на табло вахтера)
#define DEVICE_ID        "vahta-1"
