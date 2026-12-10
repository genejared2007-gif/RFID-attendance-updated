/*
  ESP32 DevKit V1 + RC522 RFID Attendance Firmware

  Features:
    - Automatic class selection: the class timetable lives in the Attendify
      database (set by the admin in the web app). The ESP32 sends each tap with
      its timestamp; the server files it under the class this student is enrolled
      in that is in session at that moment. Nobody has to open the app or choose a
      class. Class changes (for example 10:00 and 2:30 PM) need no re-upload.
    - The ESP32 also downloads the weekly timetable (every minute while online)
      and keeps it in memory so that, while offline, it knows whether a class is in
      session: taps outside class hours get the "no class" sound instead of being saved.
    - Offline attendance: taps are stored in NVS with their timestamp and are sent
      automatically over Wi-Fi when the server is reachable again (no browser needed).
    - Clock: NTP over Wi-Fi, falling back to the server's time.
    - USB host mode: when the Attendify page is connected over USB (PING every 2 s),
      the ESP32 only prints "UID:<hex>" and the browser records the scan (online or
      in its own offline queue) and sends back FEEDBACK <kind> for LED/buzzer.
    - USB registration: browser sends SCAN_CARD; ESP32 replies CARD_UID <UID>.
    - Wi-Fi registration: website activates registration mode; ESP32 sends UID.
    - USB commands: PING, EXPORT, ACK <eventId,...>, SETTIME YYYY-MM-DD HH:MM:SS,
      SETCLASS <id>, SCAN_CARD, CANCEL_SCAN, FEEDBACK <kind>, STATUS.

  Libraries:
    - MFRC522 (GithubCommunity)
    - WiFi, HTTPClient, SPI, Preferences (ESP32 board package)

  RC522 wiring:
    SS/SDA = GPIO 21
    SCK    = GPIO 18
    MOSI   = GPIO 23
    MISO   = GPIO 19
    RST    = GPIO 22
    VCC    = 3.3V
    GND    = GND

  Separate power indicator LED:
    Yellow = GPIO 33 (use a 220-330 ohm series resistor)

  RGB (common-cathode assumed; use one resistor per color channel):
    Red = GPIO 26
    Green = GPIO 27
    Blue = GPIO 32

  Buzzer:
    Passive two-wire buzzer: long (+) to GPIO 25 signal, short (-) to GND.
    Direct GPIO connection is only appropriate for a low-current piezo buzzer.
    If this is a magnetic/high-current buzzer, use a suitable driver transistor.
    Do not connect the buzzer to the extender's V pin in this direct-drive setup.
*/

// ============================================================
// 1. LIBRARIES
// ============================================================

#include <WiFi.h>
#include <HTTPClient.h>
#include <SPI.h>
#include <MFRC522.h>
#include <Preferences.h>
#include <time.h>
#include <sys/time.h>

// Must be declared before any function that uses it (the Arduino IDE
// auto-generates function prototypes near the top of the file).
enum SendResult { SEND_OK, SEND_REJECTED, SEND_FAILED, SEND_AUTH };

// ============================================================
// 2. PIN CONFIGURATION
// ============================================================

#define RFID_SS       21
#define RFID_RST      22

#define LED_R         26
#define LED_G         27
#define LED_B         32
#define POWER_LED     33  // Separate yellow LED: on while firmware is running

// Change to true if your RGB module is common anode.
#define RGB_COMMON_ANODE false

#define BUZZER_PIN    25
#define BUZZER_ENABLED true  // set to false to silence the buzzer

// ============================================================
// 3. NETWORK CONFIGURATION
// ============================================================

// Replace these placeholders with your own settings.
// Do not share your real Wi-Fi password publicly.
const char* WIFI_SSID = "SOLITAIRE";
const char* WIFI_PASSWORD = "SOLITAIRE2026!";

// Use your computer's current LAN IPv4 address.
// Example format: http://192.168.1.25:3000
const char *SERVER_URL = "http://192.168.1.2:3000";

// Must match DEVICE_API_KEY in your backend/.env file.
const char *DEVICE_API_KEY = "This_is_my_Attendify_device_api";

// ============================================================
// 4. OBJECTS AND GLOBAL VARIABLES
// ============================================================

MFRC522 rfid(RFID_SS, RFID_RST);
Preferences prefs;
WiFiClient net;

const unsigned long SCAN_GAP = 1600;
const unsigned long WIFI_RETRY_INTERVAL = 8000;
const unsigned long MODE_CHECK_INTERVAL = 1200;
const unsigned long SERVER_BACKOFF = 8000;   // pause server polling after a failure
const unsigned long HOST_TIMEOUT = 6000;     // browser PING must arrive within this time
const int MAX_QUEUE = 100;                   // fits comfortably in the NVS partition
const long GMT_OFFSET_SEC = 8 * 3600;        // Asia/Manila (UTC+8)

const char* FIRMWARE_VERSION = "attendify-2.0";

// Weekly timetable downloaded from the server (GET /api/device/schedule).
// One entry per class session: weekday (0 = Sunday), start/end minute of day.
struct Session {
  uint8_t wday;
  uint16_t startMin;
  uint16_t endMin;
  int classId;
  char name[30];
};
const int MAX_SESSIONS = 60;
Session sessions[MAX_SESSIONS];
int sessionCount = 0;
bool scheduleKnown = false;           // true after the first successful download
int earlyMinutes = 15;                // taps this long before the start still count
const unsigned long SCHEDULE_SYNC_INTERVAL = 60000;
unsigned long nextScheduleSync = 0;
unsigned long nextQueueFlush = 0;

unsigned long lastScan = 0;
unsigned long lastWifi = 0;
unsigned long nextModeCheck = 0;
unsigned long lastHostPing = 0;
unsigned long registrationScanUntil = 0;
int activeClassId = 0;

bool manualClockSet = false;
bool ntpConfigured = false;
bool wasWifiConnected = false;
bool registrationScan = false;
bool wifiRegistrationMode = false;

time_t manualEpoch = 0;
unsigned long manualMillis = 0;

String serialBuffer;

// ============================================================
// 5. RGB LED AND BUZZER - COMMON CATHODE
// ============================================================

void rgb(bool red, bool green, bool blue) {
  digitalWrite(LED_R, red ? HIGH : LOW);
  digitalWrite(LED_G, green ? HIGH : LOW);
  digitalWrite(LED_B, blue ? HIGH : LOW);
}

// RGB INDICATORS

void lightReady() {
  rgb(false, false, false); // RGB OFF while idle; yellow LED is the power indicator
}

void lightPresent() {
  rgb(false, true, false);  // GREEN
}

void lightLate() {
  rgb(false, false, true);  // BLUE
}

void lightAbsent() {
  rgb(true, false, false);  // RED
}

void lightUnregistered() {
  rgb(true, false, false);  // RED
}

void lightRegistration() {
  rgb(false, false, true);  // BLUE: registration mode
}

// Primary colours only (never mixed). Results that share a colour are told apart by their buzzer pattern.
void lightExcused() {
  rgb(false, false, true);  // BLUE
}

// BUZZER FUNCTIONS
// This is a PASSIVE two-wire buzzer. tone() generates the alternating
// signal it needs. Frequency changes the pitch/timbre; longer patterns make
// alerts easier to distinguish, but code cannot increase the buzzer's
// physical maximum loudness. Do not exceed the buzzer's rated voltage/current.

void buzzerTone(unsigned int frequencyHz, unsigned int durationMs) {
  if (!BUZZER_ENABLED || frequencyHz < 100 || durationMs == 0) return;

  tone(BUZZER_PIN, frequencyHz);  // ESP32 Arduino tone output (PWM)
  delay(durationMs);
  noTone(BUZZER_PIN);
  digitalWrite(BUZZER_PIN, LOW);
}

// Compatibility function for existing beep() calls.
void beep(unsigned long durationMs = 120) {
  buzzerTone(2100, (unsigned int)durationMs);
}

void shortBeep() {
  buzzerTone(2200, 180);
}

void mediumBeep() {
  buzzerTone(1750, 360);
}

void longBeep() {
  buzzerTone(1300, 650);
}

void warningBeep() {
  buzzerTone(2700, 260);
}

// SOUND PATTERNS — each result has a distinct audible pattern.

void startupSound() {
  buzzerTone(1500, 140);
  delay(90);
  buzzerTone(1900, 140);
  delay(90);
  buzzerTone(2300, 220);
}

// On-time / accepted attendance: two clear, short rising beeps.
void presentSound() {
  buzzerTone(2000, 180);
  delay(110);
  buzzerTone(2400, 180);
}

// Late attendance: two medium lower-pitched beeps.
void lateSound() {
  buzzerTone(1650, 360);
  delay(130);
  buzzerTone(1650, 360);
}

// Absent result: two long, low-pitched beeps.
void absentSound() {
  for (int i = 0; i < 2; i++) {
    buzzerTone(1200, 650);
    if (i < 1) delay(180);
  }
}

// Unregistered card: three short, higher-pitched warning beeps.
void unregisteredSound() {
  for (int i = 0; i < 3; i++) {
    warningBeep();
    if (i < 2) delay(130);
  }
}

// Duplicate card: one short confirmation beep.
void duplicateSound() {
  buzzerTone(2300, 120);
}

// RFID registration accepted: one longer rising two-part confirmation.
void registrationSound() {
  buzzerTone(1800, 220);
  delay(100);
  buzzerTone(2400, 320);
}

// Offline scan saved locally: one long beep followed by a short beep.
void offlineSound() {
  buzzerTone(1450, 420);
  delay(120);
  buzzerTone(1900, 180);
}

// Excused: two quick beeps, then one long high beep.
void excusedSound() {
  buzzerTone(1900, 110);
  delay(80);
  buzzerTone(1900, 110);
  delay(80);
  buzzerTone(2600, 380);
}

// No class in session for this student: a high tone sliding down to a low tone.
void noClassSound() {
  buzzerTone(2300, 150);
  buzzerTone(1900, 150);
  buzzerTone(1500, 150);
  buzzerTone(1100, 360);
}

// Wi-Fi connected: short rising chirp. Wi-Fi lost: two low falling beeps.
void wifiBackSound() {
  buzzerTone(1600, 90);
  delay(50);
  buzzerTone(2100, 140);
}

void wifiLostSound() {
  buzzerTone(1000, 140);
  delay(90);
  buzzerTone(800, 260);
}

// General/device error: four short low warning pulses.
void errorSound() {
  for (int i = 0; i < 4; i++) {
    buzzerTone(1050, 150);
    if (i < 3) delay(100);
  }
}

// ============================================================
// 6. RFID AND EVENT HELPERS
// ============================================================

String uidText() {
  String uid;

  for (byte i = 0; i < rfid.uid.size; i++) {
    if (rfid.uid.uidByte[i] < 0x10) {
      uid += '0';
    }

    uid += String(rfid.uid.uidByte[i], HEX);
  }

  uid.toUpperCase();
  return uid;
}

String eventId() {
  uint64_t mac = ESP.getEfuseMac();

  String devicePart = String((uint32_t)(mac >> 16), HEX);
  String timePart = String(micros(), HEX);
  String randomPart = String(esp_random(), HEX);

  return devicePart + "-" + timePart + "-" + randomPart;
}

String formatLocal(time_t t) {
  struct tm timeInfo;
  localtime_r(&t, &timeInfo);

  char buffer[24];
  strftime(buffer, sizeof(buffer), "%Y-%m-%d %H:%M:%S", &timeInfo);

  return String(buffer);
}

// Sets the system clock (used by SETTIME and by the server time sync).
void setSystemClock(time_t epoch) {
  struct timeval tv;
  tv.tv_sec = epoch;
  tv.tv_usec = 0;
  settimeofday(&tv, nullptr);
}

// Returns local time "YYYY-MM-DD HH:MM:SS", or "" when no clock source exists yet.
// The clock comes from NTP, from the Attendify server (works with no internet),
// or from the browser over USB (SETTIME).
String timestampNow() {
  time_t currentTime = 0;
  time(&currentTime);

  if (currentTime > 1700000000) {
    return formatLocal(currentTime);
  }

  if (manualClockSet) {
    return formatLocal(manualEpoch + (millis() - manualMillis) / 1000);
  }

  return "";
}

bool clockIsSet() {
  time_t currentTime = 0;
  time(&currentTime);
  return currentTime > 1700000000 || manualClockSet;
}

void saveActiveClass(int id); // forward declaration

// Index of a class session running now (or opening within the early window), or -1.
// Uses only the ESP32's own clock and the downloaded timetable, so it works offline.
int sessionInProgress() {
  if (!clockIsSet() || !scheduleKnown) return -1;

  time_t nowT;
  time(&nowT);
  struct tm lt;
  localtime_r(&nowT, &lt);
  int minuteOfDay = lt.tm_hour * 60 + lt.tm_min;

  int early = -1;
  for (int i = 0; i < sessionCount; i++) {
    if (sessions[i].wday != lt.tm_wday) continue;
    if (minuteOfDay >= sessions[i].startMin && minuteOfDay < sessions[i].endMin) return i;
    if (early < 0 && minuteOfDay >= sessions[i].startMin - earlyMinutes && minuteOfDay < sessions[i].startMin) early = i;
  }
  return early;
}

// Parses the plain-text timetable: "E|15" then "weekday|startMin|endMin|classId|name" per line.
void parseSchedule(const String& body) {
  int n = 0;
  int pos = 0;
  int early = earlyMinutes;

  while (pos < (int)body.length() && n < MAX_SESSIONS) {
    int nl = body.indexOf('\n', pos);
    if (nl < 0) nl = body.length();
    String line = body.substring(pos, nl);
    pos = nl + 1;
    line.trim();
    if (line.length() == 0) continue;

    if (line.startsWith("E|")) {
      early = line.substring(2).toInt();
      continue;
    }

    int p1 = line.indexOf('|');
    int p2 = line.indexOf('|', p1 + 1);
    int p3 = line.indexOf('|', p2 + 1);
    int p4 = line.indexOf('|', p3 + 1);
    if (p1 < 0 || p2 < 0 || p3 < 0 || p4 < 0) continue;

    sessions[n].wday = (uint8_t)line.substring(0, p1).toInt();
    sessions[n].startMin = (uint16_t)line.substring(p1 + 1, p2).toInt();
    sessions[n].endMin = (uint16_t)line.substring(p2 + 1, p3).toInt();
    sessions[n].classId = line.substring(p3 + 1, p4).toInt();
    line.substring(p4 + 1).toCharArray(sessions[n].name, sizeof(sessions[n].name));
    n++;
  }

  sessionCount = n;
  earlyMinutes = early;
  scheduleKnown = true;
}

// Downloads the timetable every SCHEDULE_SYNC_INTERVAL while online.
void syncScheduleIfDue() {
  if (WiFi.status() != WL_CONNECTED) return;
  if ((long)(millis() - nextScheduleSync) < 0) return;
  nextScheduleSync = millis() + SCHEDULE_SYNC_INTERVAL;

  HTTPClient http;
  http.setConnectTimeout(1500);
  http.setTimeout(2500);
  if (!http.begin(net, String(SERVER_URL) + "/api/device/schedule")) {
    nextScheduleSync = millis() + 8000;
    return;
  }
  http.addHeader("x-device-key", DEVICE_API_KEY);

  int code = http.GET();
  if (code == 200) {
    parseSchedule(http.getString());
    Serial.printf("SCHEDULE_OK sessions=%d\n", sessionCount);
  } else {
    nextScheduleSync = millis() + 8000;  // try again soon
  }
  http.end();
}

void configureNtpIfConnected() {
  if (WiFi.status() == WL_CONNECTED && !ntpConfigured) {
    configTime(GMT_OFFSET_SEC, 0, "pool.ntp.org", "time.google.com");
    ntpConfigured = true;
    Serial.println("NTP_SYNC_REQUESTED");
  }
}

// Tiny JSON helper: reads an integer value such as "class_id":12 (null/missing -> 0).
long jsonLong(const String& body, const char* key) {
  int k = body.indexOf(String("\"") + key + "\"");
  if (k < 0) return 0;

  int c = body.indexOf(':', k);
  if (c < 0) return 0;

  c++;
  while (c < (int)body.length() && body[c] == ' ') c++;

  if (c >= (int)body.length() || !isDigit(body[c])) return 0;

  return body.substring(c).toInt();
}

// ============================================================
// 7. ACTIVE CLASS + OFFLINE QUEUE STORAGE
// ============================================================

void loadConfig() {
  prefs.begin("rfidcfg", true);
  activeClassId = prefs.getInt("classId", 0);
  prefs.end();
}

// The class that was active when a card is tapped is remembered here so that
// offline scans are always filed under the correct class.
void saveActiveClass(int id) {
  if (id == activeClassId) return;

  activeClassId = id;
  prefs.begin("rfidcfg", false);
  prefs.putInt("classId", id);
  prefs.end();
}

int queueCount() {
  prefs.begin("rfidq", true);
  int count = prefs.getInt("count", 0);
  prefs.end();

  return count;
}

// Record format: eventId|uid|timestamp|classId
bool queueSave(const String& uid, const String& stamp, const String& id, int classId) {
  prefs.begin("rfidq", false);

  int count = prefs.getInt("count", 0);

  if (count >= MAX_QUEUE) {
    prefs.end();
    Serial.println("ERROR queue_full");
    return false;
  }

  String record = id + "|" + uid + "|" + stamp + "|" + String(classId);
  String key = "e" + String(count);

  prefs.putString(key.c_str(), record);
  prefs.putInt("count", count + 1);

  prefs.end();
  return true;
}

void queueAck(const String& ids) {
  prefs.begin("rfidq", false);

  int count = prefs.getInt("count", 0);
  if (count > MAX_QUEUE) count = MAX_QUEUE;

  String keep[MAX_QUEUE];
  int keptCount = 0;

  for (int i = 0; i < count; i++) {
    String record = prefs.getString(("e" + String(i)).c_str(), "");

    int separator = record.indexOf('|');
    String id = (separator > 0) ? record.substring(0, separator) : "";

    bool shouldRemove = false;
    int start = 0;

    while (start < (int)ids.length()) {
      int end = ids.indexOf(',', start);

      if (end < 0) {
        end = ids.length();
      }

      if (ids.substring(start, end) == id) {
        shouldRemove = true;
      }

      start = end + 1;
    }

    if (!shouldRemove && record.length() > 0) {
      keep[keptCount] = record;
      keptCount++;
    }
  }

  for (int i = 0; i < count; i++) {
    prefs.remove(("e" + String(i)).c_str());
  }

  for (int i = 0; i < keptCount; i++) {
    prefs.putString(("e" + String(i)).c_str(), keep[i]);
  }

  prefs.putInt("count", keptCount);
  prefs.end();

  Serial.printf("ACKED %d\n", count - keptCount);
}

// Removes the oldest saved tap (used only for a record that cannot be read).
void queueDropHead() {
  prefs.begin("rfidq", false);

  int count = prefs.getInt("count", 0);
  if (count > MAX_QUEUE) count = MAX_QUEUE;

  for (int i = 1; i < count; i++) {
    String rec = prefs.getString(("e" + String(i)).c_str(), "");
    prefs.putString(("e" + String(i - 1)).c_str(), rec);
  }

  if (count > 0) prefs.remove(("e" + String(count - 1)).c_str());
  prefs.putInt("count", count > 0 ? count - 1 : 0);
  prefs.end();
}

void exportQueue() {
  prefs.begin("rfidq", true);

  int count = prefs.getInt("count", 0);
  if (count > MAX_QUEUE) count = MAX_QUEUE;

  for (int i = 0; i < count; i++) {
    String record = prefs.getString(("e" + String(i)).c_str(), "");

    int first = record.indexOf('|');
    int second = record.indexOf('|', first + 1);
    int third = record.indexOf('|', second + 1);

    if (first < 1 || second < 0) {
      continue;
    }

    String id = record.substring(0, first);
    String uid = record.substring(first + 1, second);
    String stamp;
    long classId = 0;  // records from older firmware have no class

    if (third > 0) {
      stamp = record.substring(second + 1, third);
      classId = record.substring(third + 1).toInt();
    } else {
      stamp = record.substring(second + 1);
    }

    Serial.print("RECORD {\"eventId\":\"");
    Serial.print(id);
    Serial.print("\",\"uid\":\"");
    Serial.print(uid);
    Serial.print("\",\"timestamp\":\"");
    Serial.print(stamp);
    Serial.print("\",\"classId\":");
    Serial.print(classId);
    Serial.println("}");
  }

  prefs.end();
  Serial.println("EXPORT_END");
}

// ============================================================
// 8. SERVER COMMUNICATION
// ============================================================

// Returns the HTTP status code, or -1 when the server could not be reached.
int postJson(const String& endpoint, const String& body, String* response = nullptr) {
  if (WiFi.status() != WL_CONNECTED) {
    return -1;
  }

  HTTPClient http;
  http.setConnectTimeout(1500);
  http.setTimeout(2500);

  String url = String(SERVER_URL) + endpoint;

  if (!http.begin(net, url)) {
    return -1;
  }

  http.addHeader("Content-Type", "application/json");
  http.addHeader("x-device-key", DEVICE_API_KEY);

  int responseCode = http.POST(body);

  if (response != nullptr && responseCode > 0) {
    *response = http.getString();
  }

  http.end();

  return responseCode;
}

// LED + buzzer feedback. Used for both Wi-Fi results and browser (USB) results.
void feedback(const String& kind) {
  if (kind == "ok") {
    lightPresent();
    presentSound();
  } else if (kind == "late") {
    lightLate();
    lateSound();
  } else if (kind == "absent") {
    lightAbsent();
    absentSound();
  } else if (kind == "excused") {
    lightExcused();
    excusedSound();
  } else if (kind == "dup") {
    lightAbsent();
    duplicateSound();
  } else if (kind == "unreg") {
    lightUnregistered();
    unregisteredSound();
  } else if (kind == "noclass") {
    lightAbsent();
    noClassSound();
  } else if (kind == "offline") {
    lightPresent();
    offlineSound();
  } else {
    lightAbsent();
    errorSound();
  }
}

// Sends one tap. The server picks the class from the timetable (class id 0 = automatic).
// quiet = true is used when flushing the offline queue: no lights or sounds.
SendResult sendOnline(
  const String& uid,
  const String& stamp,
  const String& id,
  int classId,
  bool quiet
) {
  String body =
    "{\"uid\":\"" + uid +
    "\",\"timestamp\":\"" + stamp +
    "\",\"event_id\":\"" + id + "\"";

  // Taps saved by older firmware carry a class id; new taps leave it out.
  if (classId > 0) {
    body += ",\"class_id\":" + String(classId);
  }

  body += "}";

  String response;
  int code = postJson("/api/attendance/scan", body, &response);
  response.replace(" ", "");

  if (code >= 200 && code < 300) {
    bool duplicate = response.indexOf("\"duplicate\":true") >= 0;
    const char* shown = "on_time";
    const char* kind = "ok";

    if (response.indexOf("\"status\":\"excused\"") >= 0) {
      shown = "excused"; kind = "excused";
    } else if (duplicate) {
      shown = "duplicate"; kind = "dup";
    } else if (response.indexOf("\"status\":\"late\"") >= 0) {
      shown = "late"; kind = "late";
    } else if (response.indexOf("\"status\":\"absent\"") >= 0) {
      shown = "absent"; kind = "absent";
    }

    if (!quiet) feedback(kind);
    Serial.printf("ONLINE_SAVED %s\n", shown);
    return SEND_OK;
  }

  // The server answered but refused the tap: do NOT queue it.
  if (code == 404) {
    if (!quiet) feedback("unreg");
    Serial.println("ERROR unregistered_card");
    return SEND_REJECTED;
  }

  if (code == 409 && response.indexOf("\"reason\":\"no_class\"") >= 0) {
    if (!quiet) feedback("noclass");
    Serial.println("ERROR no_class_in_session");
    return SEND_REJECTED;
  }

  if (code == 400 || code == 409) {
    if (!quiet) feedback("error");
    Serial.println("ERROR rejected_by_server");
    return SEND_REJECTED;
  }

  if (code == 401 || code == 403) {
    if (!quiet) feedback("error");
    Serial.println("ERROR bad_device_key");
    return SEND_AUTH;
  }

  // -1 (unreachable), timeouts and 5xx: keep the tap in the offline queue.
  return SEND_FAILED;
}

// Sends saved taps over Wi-Fi, one every few seconds, so nobody has to plug the reader into a computer.
void flushQueueWifi() {
  if (WiFi.status() != WL_CONNECTED || hostPresent()) return;
  if ((long)(millis() - nextQueueFlush) < 0) return;
  nextQueueFlush = millis() + 2500;

  prefs.begin("rfidq", true);
  int count = prefs.getInt("count", 0);
  String record = (count > 0) ? prefs.getString("e0", "") : String("");
  prefs.end();

  if (count <= 0) return;

  // Record format: eventId|uid|timestamp|classId
  int p1 = record.indexOf('|');
  int p2 = record.indexOf('|', p1 + 1);
  int p3 = record.indexOf('|', p2 + 1);
  if (p1 < 0 || p2 < 0 || p3 < 0) {
    queueDropHead();  // unreadable record: drop it so it cannot block the queue
    Serial.println("QUEUE_DROPPED unreadable");
    return;
  }

  String id = record.substring(0, p1);
  String uid = record.substring(p1 + 1, p2);
  String stamp = record.substring(p2 + 1, p3);
  int classId = record.substring(p3 + 1).toInt();

  SendResult r = sendOnline(uid, stamp, id, classId, true);
  if (r == SEND_OK || r == SEND_REJECTED) {
    queueAck(id);
    Serial.printf("QUEUE_SENT %s\n", r == SEND_OK ? "saved" : "dropped");
  } else {
    nextQueueFlush = millis() + 8000;  // server unreachable or key wrong: try later
  }
}

// Polls the server for the reader mode and the class currently selected in the
// web app. Also syncs the clock from the server, so offline classrooms without
// internet (no NTP) still get a correct time as long as the server is on the LAN.
void checkDeviceMode() {
  if (WiFi.status() != WL_CONNECTED) {
    return;
  }

  if ((long)(millis() - nextModeCheck) < 0) {
    return;
  }

  nextModeCheck = millis() + MODE_CHECK_INTERVAL;

  HTTPClient http;
  http.setConnectTimeout(1200);
  http.setTimeout(1500);

  // Each poll is also the reader's heartbeat; it reports Wi-Fi signal, saved taps and firmware.
  String url = String(SERVER_URL) + "/api/device/mode?rssi=" + String(WiFi.RSSI()) +
               "&q=" + String(queueCount()) + "&fw=" + FIRMWARE_VERSION;

  if (!http.begin(net, url)) {
    nextModeCheck = millis() + SERVER_BACKOFF;
    return;
  }

  http.addHeader("x-device-key", DEVICE_API_KEY);

  int responseCode = http.GET();

  if (responseCode == 200) {
    String responseBody = http.getString();
    responseBody.replace(" ", "");

    wifiRegistrationMode = responseBody.indexOf("\"mode\":\"registration\"") >= 0;
    // Class selection is automatic (timetable on the server); nothing to apply here.

    if (!clockIsSet()) {
      long epoch = jsonLong(responseBody, "epoch");
      if (epoch > 1700000000L) {
        setSystemClock((time_t)epoch);
        Serial.println("TIME_SYNCED_FROM_SERVER");
      }
    }
  } else {
    // Server unreachable: stop polling for a while so scanning stays responsive.
    wifiRegistrationMode = false;
    nextModeCheck = millis() + SERVER_BACKOFF;
  }

  http.end();
}

bool sendRegistrationUid(const String& uid) {
  String body = "{\"uid\":\"" + uid + "\"}";

  int code = postJson("/api/rfid/registration/scan", body);
  return code >= 200 && code < 300;
}

// ============================================================
// 9. USB SERIAL COMMANDS (used by the web app via Web Serial)
// ============================================================

bool hostPresent() {
  return lastHostPing != 0 && millis() - lastHostPing < HOST_TIMEOUT;
}

void parseCommand(String line) {
  line.trim();

  if (line == "PING") {
    lastHostPing = millis();
    Serial.println("PONG");
    return;
  }

  if (line == "EXPORT") {
    exportQueue();
    return;
  }

  if (line == "SCAN_CARD") {
    registrationScan = true;
    registrationScanUntil = millis() + 30000;
    lightRegistration();
    Serial.println("SCAN_READY");
    return;
  }

  if (line == "CANCEL_SCAN") {
    registrationScan = false;
    lightReady();
    Serial.println("SCAN_CANCELLED");
    return;
  }

  if (line.startsWith("FEEDBACK ")) {
    feedback(line.substring(9));
    delay(180);
    lightReady();
    return;
  }

  if (line.startsWith("ACK ")) {
    queueAck(line.substring(4));
    return;
  }

  if (line.startsWith("SETCLASS ")) {
    saveActiveClass(line.substring(9).toInt());
    Serial.printf("CLASS_OK %d\n", activeClassId);
    return;
  }

  if (line.startsWith("SETTIME ")) {
    String value = line.substring(8);

    struct tm timeInfo = {};
    int year, month, day, hour, minute, second;

    int parsed = sscanf(
      value.c_str(),
      "%d-%d-%d %d:%d:%d",
      &year,
      &month,
      &day,
      &hour,
      &minute,
      &second
    );

    if (parsed == 6) {
      timeInfo.tm_year = year - 1900;
      timeInfo.tm_mon = month - 1;
      timeInfo.tm_mday = day;
      timeInfo.tm_hour = hour;
      timeInfo.tm_min = minute;
      timeInfo.tm_sec = second;
      timeInfo.tm_isdst = -1;

      manualEpoch = mktime(&timeInfo);
      manualMillis = millis();
      manualClockSet = true;
      setSystemClock(manualEpoch);

      Serial.println("TIME_OK");
    } else {
      Serial.println("ERROR invalid_time");
    }

    return;
  }

  if (line == "STATUS") {
    Serial.printf(
      "STATUS queue=%d class=%d schedule=%d sessions=%d wifi=%d clock=%d host=%d\n",
      queueCount(),
      activeClassId,
      scheduleKnown ? 1 : 0,
      sessionCount,
      WiFi.status() == WL_CONNECTED ? 1 : 0,
      clockIsSet() ? 1 : 0,
      hostPresent() ? 1 : 0
    );
    return;
  }

  Serial.println("ERROR unknown_command");
}

void serialTask() {
  while (Serial.available()) {
    char character = Serial.read();

    if (character == '\n') {
      parseCommand(serialBuffer);
      serialBuffer = "";
    } else if (
      character != '\r' &&
      serialBuffer.length() < 300
    ) {
      serialBuffer += character;
    }
  }
}

// ============================================================
// 10. SETUP
// ============================================================

void setup() {
  Serial.begin(115200);

  pinMode(LED_R, OUTPUT);
  pinMode(LED_G, OUTPUT);
  pinMode(LED_B, OUTPUT);

  // Separate yellow power indicator. This indicates that setup() has started
  // and the firmware is running; it is not a mains/USB power indicator.
  pinMode(POWER_LED, OUTPUT);
  digitalWrite(POWER_LED, HIGH);

  if (BUZZER_ENABLED) {
    pinMode(BUZZER_PIN, OUTPUT);
    digitalWrite(BUZZER_PIN, LOW);
  }

  lightReady();
  loadConfig();

  SPI.begin(18, 19, 23, RFID_SS);
  rfid.PCD_Init();

  WiFi.mode(WIFI_STA);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);

  configureNtpIfConnected();
  wasWifiConnected = (WiFi.status() == WL_CONNECTED);
  lastWifi = millis();

  startupSound();
  Serial.println("READY");
}

// ============================================================
// 11. MAIN LOOP
// ============================================================

void finishCard() {
  rfid.PICC_HaltA();
  rfid.PCD_StopCrypto1();
}

void loop() {
  serialTask();
  checkDeviceMode();

  // Request NTP again after every Wi-Fi reconnection, including after reboot.
  bool wifiConnected = (WiFi.status() == WL_CONNECTED);
  if (wifiConnected && !wasWifiConnected) {
    ntpConfigured = false;
    configureNtpIfConnected();
  }
  if (wifiConnected != wasWifiConnected) {
    if (wifiConnected) {
      wifiBackSound();
      nextScheduleSync = 0;   // fetch the timetable right away
    } else {
      wifiLostSound();
    }
  }
  wasWifiConnected = wifiConnected;

  syncScheduleIfDue();
  flushQueueWifi();

  // Reconnect to Wi-Fi when disconnected.
  if (
    WiFi.status() != WL_CONNECTED &&
    millis() - lastWifi > WIFI_RETRY_INTERVAL
  ) {
    lastWifi = millis();

    WiFi.disconnect();
    WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  }

  // USB card-registration request expires so it can never swallow a real scan.
  if (registrationScan && millis() > registrationScanUntil) {
    registrationScan = false;
    lightReady();
  }

  // Prevent repeated reads of the same card.
  if (millis() - lastScan < SCAN_GAP) {
    delay(4);
    return;
  }

  if (!rfid.PICC_IsNewCardPresent()) {
    delay(4);
    return;
  }

  if (!rfid.PICC_ReadCardSerial()) {
    delay(4);
    return;
  }

  lastScan = millis();

  String uid = uidText();

  // ---- USB registration: browser asked for the next card (SCAN_CARD) ----
  if (registrationScan) {
    registrationScan = false;

    Serial.println("CARD_UID " + uid);
    lightPresent();
    registrationSound();

    finishCard();
    delay(180);
    lightReady();
    return;
  }

  // ---- Wi-Fi registration: website activated registration mode ----
  if (wifiRegistrationMode) {
    if (sendRegistrationUid(uid)) {
      lightPresent();
      registrationSound();
      wifiRegistrationMode = false;
      Serial.println("WIFI_REGISTRATION_SENT");
    } else {
      lightAbsent();
      errorSound();
      Serial.println("ERROR registration_send_failed");
    }

    finishCard();
    delay(180);
    lightReady();
    return;
  }

  // ---- Browser connected over USB: the web app records the scan ----
  // The browser posts it to the server when online, or stores it in its own
  // offline queue, and sends back FEEDBACK <kind> for the LED/buzzer.
  if (hostPresent()) {
    Serial.println("UID:" + uid);
    finishCard();
    return;
  }

  // ---- Standalone attendance (Wi-Fi, with offline queue) ----
  String stamp = timestampNow();
  String id = eventId();

  if (stamp.length() == 0) {
    feedback("error");
    Serial.println("ERROR clock_not_set");
  } else {
    SendResult result = SEND_FAILED;

    // Online: the server decides which class this tap belongs to.
    if (WiFi.status() == WL_CONNECTED) {
      result = sendOnline(uid, stamp, id, 0, false);
    }

    if (result == SEND_FAILED) {
      // Offline (or server unreachable). The downloaded timetable tells us whether
      // any class is in session; outside class hours there is nothing to save.
      if (scheduleKnown && sessionInProgress() < 0) {
        feedback("noclass");
        Serial.println("ERROR no_class_in_session");
      } else if (queueSave(uid, stamp, id, 0)) {
        feedback("offline");
        Serial.println("OFFLINE_SAVED");
      } else {
        feedback("error");
      }
    }
  }

  finishCard();
  delay(180);
  lightReady();
}
