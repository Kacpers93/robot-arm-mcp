#pragma once
#include <Arduino.h>

// ── Mode ──────────────────────────────────────────────────────────────────────
enum Mode { MANUAL, AUTO };
extern Mode   currentMode;
extern String lastAction;

// ── Event buffer ──────────────────────────────────────────────────────────────
struct Event {
  String        type;
  String        data;
  unsigned long timestamp;
};

// ── API ───────────────────────────────────────────────────────────────────────
void   logEvent(const String& type, const String& data);
void   setMode(const String& m);
String getStatusJson();
void   runAutoLogic();   // call only when currentMode == AUTO
