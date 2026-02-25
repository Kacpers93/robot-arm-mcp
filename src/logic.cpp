#include "logic.h"
#include "hardware.h"
#include <ArduinoJson.h>

// ── State ─────────────────────────────────────────────────────────────────────
Mode   currentMode = MANUAL;
String lastAction  = "none";

// ── Circular event buffer (last 10) ───────────────────────────────────────────
static const int EVENT_BUF = 10;
static Event     _events[EVENT_BUF];
static int       _head  = 0;
static int       _count = 0;

void logEvent(const String& type, const String& data) {
  _events[_head] = {type, data, millis()};
  _head = (_head + 1) % EVENT_BUF;
  if (_count < EVENT_BUF) _count++;
  lastAction = type;
}

// ── Mode ──────────────────────────────────────────────────────────────────────
void setMode(const String& m) {
  currentMode = (m == "auto") ? AUTO : MANUAL;
}

// ── Status JSON ───────────────────────────────────────────────────────────────
String getStatusJson() {
  StaticJsonDocument<320> doc;
  doc["mode"]        = (currentMode == AUTO) ? "auto" : "manual";
  doc["uptime_s"]    = millis() / 1000UL;
  doc["last_action"] = lastAction;
  doc["paused"]      = isPaused;

  JsonArray pos = doc.createNestedArray("positions");
  for (int i = 0; i < SERVO_COUNT; i++) pos.add(servoAngles[i]);

  if (_count > 0) {
    int last = (_head + EVENT_BUF - 1) % EVENT_BUF;
    doc["last_event"] = _events[last].type;
  } else {
    doc["last_event"] = "none";
  }

  String out;
  serializeJson(doc, out);
  return out;
}

// ── Auto mode – triggered from loop() ────────────────────────────────────────
void runAutoLogic() {
  static unsigned long _lastCheck = 0;
  unsigned long now = millis();
  if (now - _lastCheck < 2000UL) return;
  _lastCheck = now;

  float dist = readUltrasonic();
  if (dist > 0.0f && dist < 5.0f) {
    logEvent("auto_grab", String(dist, 1));
    goToPreset("grab");
  }
}
