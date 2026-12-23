/*
 * Vahta — термінал вахти (ESP32 DevKit v1 + PN532 SPI + OLED SH1106 1.3" I2C).
 *
 * «Тонкий клієнт» (п. 1.2 ТЗ): зчитує UID мітки, надсилає POST /api/scan,
 * показує на OLED рядки line1/line2 від сервера і подає сигнал зумером/LED.
 *
 * Бібліотеки (Arduino Library Manager):
 *   - Adafruit PN532      (+ Adafruit BusIO)
 *   - U8g2                (olikraus)
 *   - ArduinoJson 7.x     (bblanchon)
 *
 * Пінаут (п. 2.2 ТЗ):
 *   PN532  SCK/MISO/MOSI/SS -> GPIO 18/19/23/5  (DIP: 1-OFF, 2-ON = SPI), VCC -> VIN (5V)
 *   OLED   SDA/SCL          -> GPIO 21/22, VCC -> 3.3V, адреса 0x3C
 *   Зумер  I/O              -> GPIO 25
 *   LED    зелений/червоний -> GPIO 26/27 (через 220 Ом)
 */

#include <Arduino.h>
#include <WiFi.h>
#include <HTTPClient.h>
#include <SPI.h>
#include <Wire.h>
#include <Adafruit_PN532.h>
#include <U8g2lib.h>
#include <ArduinoJson.h>

#include "config.h"

// ---------- Піни ----------
#define PIN_PN532_SCK   18
#define PIN_PN532_MISO  19
#define PIN_PN532_MOSI  23
#define PIN_PN532_SS     5
#define PIN_BUZZER      25
#define PIN_LED_GREEN   26
#define PIN_LED_RED     27

// ---------- Таймінги ----------
const uint32_t DEBOUNCE_MS        = 2500;   // захист від повторного зчитування (п. 6)
const uint32_t RESULT_SHOW_MS     = 3000;   // скільки тримати результат на екрані
const uint32_t HEALTH_INTERVAL_MS = 10000;  // пінг сервера для онлайн-статусу
const uint32_t WIFI_RETRY_MS      = 20000;  // повна спроба: асоціація + DHCP у завантаженій мережі
const uint32_t INET_CHECK_MS      = 60000;  // як часто перевіряти, чи є інтернет, коли сервер мовчить
const uint16_t HTTP_TIMEOUT_MS    = 6000;   // із запасом на TLS-рукостискання до сервера в інтернеті

Adafruit_PN532 nfc(PIN_PN532_SCK, PIN_PN532_MISO, PIN_PN532_MOSI, PIN_PN532_SS);
U8G2_SH1106_128X64_NONAME_F_HW_I2C oled(U8G2_R0, /* reset=*/U8X8_PIN_NONE);

String   lastUid;
uint32_t lastUidAt      = 0;
uint32_t resultUntil    = 0;
uint32_t lastHealthAt   = 0;
uint32_t lastWifiTry    = 0;
bool     serverOnline   = false;
bool     idleDrawn      = false;

// Діагностика: причина показується на екрані й у Serial Monitor (115200)
volatile uint8_t wifiReason     = 0;      // код останнього відключення (пишеться із задачі Wi-Fi)
volatile bool    wifiAssociated = false;  // точка прийняла, але IP-адреси ще може не бути
bool     wifiWasUp      = false;
String   serverReason   = "Перевірка...";
uint32_t lastInetAt     = 0;

// ---------- Індикація ----------

void beep(uint8_t times, uint16_t onMs = 80, uint16_t offMs = 80) {
  for (uint8_t i = 0; i < times; i++) {
    digitalWrite(PIN_BUZZER, HIGH);
    delay(onMs);
    digitalWrite(PIN_BUZZER, LOW);
    if (i + 1 < times) delay(offMs);
  }
}

void leds(bool green, bool red) {
  digitalWrite(PIN_LED_GREEN, green ? HIGH : LOW);
  digitalWrite(PIN_LED_RED, red ? HIGH : LOW);
}

// Виводить рядок по центру; якщо задовгий — зменшує шрифт.
void drawCentered(const String &text, int y, const uint8_t *font) {
  oled.setFont(font);
  int w = oled.getUTF8Width(text.c_str());
  if (w > 128) {
    oled.setFont(u8g2_font_5x8_t_cyrillic);
    w = oled.getUTF8Width(text.c_str());
  }
  oled.drawUTF8(max(0, (128 - w) / 2), y, text.c_str());
}

void showScreen(const String &line1, const String &line2, const String &footer = "") {
  oled.clearBuffer();
  drawCentered(line1, 24, u8g2_font_6x13_t_cyrillic);
  drawCentered(line2, 44, u8g2_font_6x13_t_cyrillic);
  if (footer.length()) drawCentered(footer, 62, u8g2_font_5x8_t_cyrillic);
  oled.sendBuffer();
}

String wifiReasonText() {
  if (wifiAssociated) return "Немає IP-адреси";
  switch (wifiReason) {
    case 0:
      return "Підключення...";
    case WIFI_REASON_NO_AP_FOUND:
    case WIFI_REASON_NO_AP_FOUND_W_COMPATIBLE_SECURITY:
    case WIFI_REASON_NO_AP_FOUND_IN_AUTHMODE_THRESHOLD:
    case WIFI_REASON_NO_AP_FOUND_IN_RSSI_THRESHOLD:
      return "Мережу не знайдено";
    case WIFI_REASON_AUTH_FAIL:
    case WIFI_REASON_4WAY_HANDSHAKE_TIMEOUT:
    case WIFI_REASON_HANDSHAKE_TIMEOUT:
      return "Перевірте пароль";
    default:
      return "Відмова, код " + String((int)wifiReason);
  }
}

void showIdle() {
  if (WiFi.status() != WL_CONNECTED) {
    showScreen("Немає Wi-Fi", wifiReasonText(), WIFI_SSID);
    leds(false, true);
  } else if (!serverOnline) {
    showScreen("Сервер недоступний", serverReason, "Ручний режим на ПК");
    leds(false, true);
  } else {
    showScreen("Прикладіть", "перепустку або ключ", DEVICE_ID);
    leds(false, false);
  }
  idleDrawn = true;
}

// Реакція на статус від сервера
void indicate(const String &status) {
  if (status == "issued") {
    leds(true, false); beep(1, 120);
  } else if (status == "returned") {
    leds(true, false); beep(2, 70, 90);            // 2 короткі сигнали (п. 5.2)
  } else if (status == "wait_key") {
    leds(true, false); beep(1, 40);
  } else {                                          // need_user, unknown, blocked, error
    leds(false, true); beep(1, 400);
  }
}

// ---------- Мережа ----------

void onWifiEvent(arduino_event_id_t event, arduino_event_info_t info) {
  if (event == ARDUINO_EVENT_WIFI_STA_CONNECTED) {
    wifiAssociated = true;
  } else if (event == ARDUINO_EVENT_WIFI_STA_DISCONNECTED) {
    wifiAssociated = false;
    uint8_t reason = info.wifi_sta_disconnected.reason;
    if (reason != WIFI_REASON_ASSOC_LEAVE) wifiReason = reason;  // LEAVE — це наш власний disconnect()
  }
}

// Друкує в Serial мережі, які бачить термінал (ESP32 працює лише на 2,4 ГГц).
void printNetworks() {
  int n = WiFi.scanNetworks();
  Serial.printf("Шукаю \"%s\". Видно мереж: %d\n", WIFI_SSID, n);
  for (int i = 0; i < n; i++) {
    Serial.printf("  \"%s\"  %d dBm%s\n", WiFi.SSID(i).c_str(), (int)WiFi.RSSI(i),
                  WiFi.encryptionType(i) == WIFI_AUTH_OPEN ? "  відкрита" : "");
  }
  WiFi.scanDelete();
}

void ensureWifi() {
  bool up = WiFi.status() == WL_CONNECTED;
  if (up != wifiWasUp) {
    wifiWasUp = up;
    serverOnline = false;
    serverReason = "Перевірка...";
    idleDrawn = false;           // інакше після підключення лишався б напис «Немає Wi-Fi»
    lastHealthAt = 0;            // перевірити сервер одразу
    lastInetAt = 0;
    lastWifiTry = millis();
    if (up) {
      wifiReason = 0;
      Serial.printf("Wi-Fi підключено: IP %s, MAC %s, %d dBm\n", WiFi.localIP().toString().c_str(),
                    WiFi.macAddress().c_str(), (int)WiFi.RSSI());
    } else {
      Serial.println("Wi-Fi втрачено");
    }
  }
  if (up) return;

  static String shown;
  String reason = wifiReasonText();
  if (reason != shown) {
    shown = reason;
    idleDrawn = false;
    Serial.printf("Немає Wi-Fi: %s (код %d)\n", reason.c_str(), (int)wifiReason);
  }

  if (millis() - lastWifiTry < WIFI_RETRY_MS) return;
  WiFi.disconnect();
  if (wifiReason == WIFI_REASON_NO_AP_FOUND) printNetworks();
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  lastWifiTry = millis();
}

// Чи випускає мережа в інтернет. Адреса Google віддає порожню відповідь 204; сторінка входу
// у Wi-Fi підміняє її своєю.
bool internetOpen() {
  HTTPClient http;
  http.setTimeout(HTTP_TIMEOUT_MS);
  http.begin("http://connectivitycheck.gstatic.com/generate_204");
  int code = http.GET();
  http.end();
  Serial.printf("Перевірка інтернету: код %d\n", code);
  return code == 204;
}

void setServerReason(const String &reason) {
  if (reason != serverReason) idleDrawn = false;
  serverReason = reason;
}

void checkHealth() {
  if (WiFi.status() != WL_CONNECTED) return;
  if (millis() - lastHealthAt < HEALTH_INTERVAL_MS && lastHealthAt != 0) return;
  HTTPClient http;
  http.setTimeout(HTTP_TIMEOUT_MS);
  http.begin(String(SERVER_URL) + "/api/health");
  http.addHeader("X-Device-Id", DEVICE_ID);
  int code = http.GET();
  // Сторінка входу у Wi-Fi теж може відповісти 200, тому перевіряємо й вміст
  bool ok = code == 200 && http.getString().indexOf("\"status\"") >= 0;
  http.end();
  if (ok != serverOnline) {
    idleDrawn = false;
    if (ok) Serial.println("Сервер на зв'язку");
  }
  serverOnline = ok;
  if (!ok) {
    Serial.printf("Сервер %s не відповів як слід: код %d\n", SERVER_URL, code);
    if (lastInetAt == 0 || millis() - lastInetAt >= INET_CHECK_MS) {
      bool open = internetOpen();
      lastInetAt = millis();
      if (!open) setServerReason("Wi-Fi без інтернету");
      else if (code > 0) setServerReason("Код відповіді " + String(code));
      else setServerReason("Немає з'єднання");
    }
  } else {
    lastInetAt = 0;
  }
  lastHealthAt = millis();
}

bool sendScan(const String &uid, String &status, String &line1, String &line2) {
  if (WiFi.status() != WL_CONNECTED) return false;
  HTTPClient http;
  http.setTimeout(HTTP_TIMEOUT_MS);
  http.begin(String(SERVER_URL) + "/api/scan");
  http.addHeader("Content-Type", "application/json");
  http.addHeader("X-Device-Key", DEVICE_KEY);

  JsonDocument req;
  req["device_id"] = DEVICE_ID;
  req["uid"] = uid;
  String body;
  serializeJson(req, body);

  int code = http.POST(body);
  if (code != 200) {
    Serial.printf("Скан не прийнято: код %d\n", code);
    http.end();
    if (code == 401) { status = "error"; line1 = "Невірний ключ"; line2 = "термінала"; return true; }
    return false;
  }
  JsonDocument resp;
  DeserializationError err = deserializeJson(resp, http.getString());
  http.end();
  if (err) return false;
  status = resp["status"].as<String>();
  line1  = resp["line1"].as<String>();
  line2  = resp["line2"].as<String>();
  return true;
}

// ---------- NFC ----------

String uidToHex(const uint8_t *uid, uint8_t len) {
  static const char hex[] = "0123456789ABCDEF";
  String s;
  for (uint8_t i = 0; i < len; i++) {
    s += hex[uid[i] >> 4];
    s += hex[uid[i] & 0x0F];
  }
  return s;
}

// ---------- Arduino ----------

void setup() {
  Serial.begin(115200);
  pinMode(PIN_BUZZER, OUTPUT);
  pinMode(PIN_LED_GREEN, OUTPUT);
  pinMode(PIN_LED_RED, OUTPUT);
  leds(false, false);

  oled.begin();
  oled.enableUTF8Print();
  showScreen("Vahta", "Запуск...");

  nfc.begin();
  uint32_t version = nfc.getFirmwareVersion();
  if (!version) {
    Serial.println("PN532 не знайдено");
    showScreen("ПОМИЛКА", "PN532 не знайдено", "перевірте DIP / SPI");
    leds(false, true);
    while (true) { beep(1, 500); delay(3000); }
  }
  nfc.SAMConfig();

  WiFi.onEvent(onWifiEvent);
  WiFi.mode(WIFI_STA);
  WiFi.setAutoReconnect(true);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  lastWifiTry = millis();
  beep(1, 50);
}

void loop() {
  ensureWifi();
  checkHealth();

  if (resultUntil && millis() > resultUntil) {
    resultUntil = 0;
    idleDrawn = false;
  }
  if (!resultUntil && !idleDrawn) showIdle();

  uint8_t uid[7];
  uint8_t uidLen = 0;
  // Короткий таймаут, щоб цикл не блокувався і Wi-Fi/health оброблялись
  if (!nfc.readPassiveTargetID(PN532_MIFARE_ISO14443A, uid, &uidLen, 100)) return;

  String hex = uidToHex(uid, uidLen);
  if (hex == lastUid && millis() - lastUidAt < DEBOUNCE_MS) {
    lastUidAt = millis();   // мітка ще лежить на зчитувачі
    return;
  }
  lastUid = hex;
  lastUidAt = millis();
  Serial.printf("UID: %s\n", hex.c_str());

  String status, line1, line2;
  if (sendScan(hex, status, line1, line2)) {
    serverOnline = true;
    showScreen(line1, line2);
    indicate(status);
  } else {
    serverOnline = false;
    showScreen("Немає зв'язку", "із сервером", "видайте ключ вручну");
    indicate("error");
  }
  resultUntil = millis() + RESULT_SHOW_MS;
}
