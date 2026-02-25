#include "mcp.h"
#include "hardware.h"
#include "logic.h"
#include <ArduinoJson.h>

void setupMCP() {
  Serial.begin(115200);
}

void handleSerial() {
  if (!Serial.available()) return;

  String line = Serial.readStringUntil('\n');
  line.trim();
  if (line.length() == 0)      return;
  if (line.charAt(0) == '#')   return;  // skip servo-log lines
  if (line.charAt(0) != '{')   return;  // not JSON

  StaticJsonDocument<256> req;
  if (deserializeJson(req, line) != DeserializationError::Ok) {
    Serial.println(F("{\"error\":\"json parse error\"}"));
    return;
  }

  const char* cmd = req["cmd"] | "";
  StaticJsonDocument<256> resp;

  // ── status ─────────────────────────────────────────────────────────────────
  if (strcmp(cmd, "status") == 0) {
    Serial.println(getStatusJson());
    return;

  // ── move_delta ─────────────────────────────────────────────────────────────
  } else if (strcmp(cmd, "move_delta") == 0) {
    JsonArray arr = req["d"].as<JsonArray>();
    if (arr.isNull() || arr.size() != 5) {
      Serial.println(F("{\"error\":\"d must be array[5]\"}"));
      return;
    }
    int deltas[5];
    for (int i = 0; i < 5; i++) deltas[i] = arr[i].as<int>();
    bool ok = moveDelta(deltas);
    logEvent("move_delta", ok ? "ok" : "out_of_range");
    resp["ok"] = ok;
    JsonArray pos = resp.createNestedArray("positions");
    for (int i = 0; i < SERVO_COUNT; i++) pos.add(servoAngles[i]);

  // ── gripper_set ────────────────────────────────────────────────────────────
  } else if (strcmp(cmd, "gripper_set") == 0) {
    int angle = req["angle"] | -1;
    if (angle < 0) { Serial.println(F("{\"error\":\"missing angle\"}")); return; }
    setGripper(angle);
    logEvent("gripper_set", String(servoAngles[4]));
    resp["ok"]    = true;
    resp["angle"] = servoAngles[4];

  // ── ultrasonic ─────────────────────────────────────────────────────────────
  } else if (strcmp(cmd, "ultrasonic") == 0) {
    float dist = readUltrasonic();
    resp["distance_cm"] = dist;
    resp["pulse_us"]    = lastUltrasonicPulse_us;

  // ── preset_go ──────────────────────────────────────────────────────────────
  } else if (strcmp(cmd, "preset_go") == 0) {
    const char* name = req["name"] | "";
    goToPreset(String(name));
    logEvent("preset_go", String(name));
    resp["ok"]   = true;
    resp["name"] = name;

  // ── mode_set ───────────────────────────────────────────────────────────────
  } else if (strcmp(cmd, "mode_set") == 0) {
    const char* mode = req["mode"] | "manual";
    setMode(String(mode));
    logEvent("mode_set", String(mode));
    resp["ok"]   = true;
    resp["mode"] = mode;

  // ── detach ─────────────────────────────────────────────────────────────────
  } else if (strcmp(cmd, "detach") == 0) {
    detachAllServos();
    logEvent("detach", "ok");
    resp["ok"] = true;

  // ── unknown ────────────────────────────────────────────────────────────────
  } else {
    resp["error"] = "unknown command";
  }

  String out;
  serializeJson(resp, out);
  Serial.println(out);
}
