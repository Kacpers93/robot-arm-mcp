#!/usr/bin/env python3
"""╬ ARCHIWUM – jednorazowy skrypt migracyjny (wykonany 24.02.2026) ╝

Cel: przepisał hardware.cpp aby używał makr CFG_ zamiast hardcoded stałych,
     przygotowując firmware pod generowanie config_generated.h.

Dlaczego w archiwum:
    Migracja zakończona — hardware.cpp używa już CFG_ makr.
    Ponowne uruchomienie uszkodziłoby aktualny plik.
"""
import sys, os

root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
path = os.path.join(root, "src", "hardware.cpp")

with open(path, encoding="utf-8") as f:
    src = f.read()

def patch(src, old, new, label):
    if old not in src:
        print(f"SKIP (already done?): {label}")
        return src
    result = src.replace(old, new, 1)
    print(f"OK: {label}")
    return result

# ── 1. Replace the constants block ────────────────────────────────────────────
OLD1 = (
    "const int SERVO_PINS[SERVO_COUNT] = {5, 6, 9, 10, 11};\n"
    "\n"
    "//                                      S1   S2   S3   S4   S5(gripper)\n"
    "const int  SERVO_HOME   [SERVO_COUNT] = { 90,  60,  30,  90,  90};\n"
    "const int  SERVO_MIN    [SERVO_COUNT] = { 20,  20,  10,  20,  80};\n"
    "const int  SERVO_MAX    [SERVO_COUNT] = {160, 170, 170, 160, 130};\n"
    "// S4 (index 3) is now hardwired \u2013 no servo physically present\n"
    "const bool SERVO_ENABLED[SERVO_COUNT] = {true, true, true, false, true};\n"
    "\n"
    "// Starting angles when robot is lying flat / power-off resting position.\n"
    "// !! FILL THESE IN after measuring with servo_test.py !!\n"
    "// Set each to the angle the servo naturally rests at when robot is laid down.\n"
    "const int  SERVO_LYING [SERVO_COUNT] = { 90, 170,  10,  90,  80};  // TODO: measure\n"
    "\n"
    "const float         STEP_DEGREES       = 1.0f;\n"
    "const int           STEP_DELAY_MS      = 100;\n"
    "const unsigned long CAP_CHARGE_DELAY_MS = 1500;\n"
    "const unsigned long BUTTON_DEBOUNCE_MS  = 120;\n"
    "// Auto-detach all servos after this many ms of inactivity to prevent overheating\n"
    "const unsigned long IDLE_TIMEOUT_MS     = 8000;"
)
NEW1 = (
    "// All values come from include/config_generated.h (auto-generated from\n"
    "// config/robot_config.py).  Do not hard-code numbers here.\n"
    "\n"
    "const int  SERVO_PINS   [SERVO_COUNT] = CFG_SERVO_PINS;\n"
    "const int  SERVO_HOME   [SERVO_COUNT] = CFG_SERVO_HOME;\n"
    "const int  SERVO_MIN    [SERVO_COUNT] = CFG_SERVO_MIN;\n"
    "const int  SERVO_MAX    [SERVO_COUNT] = CFG_SERVO_MAX;\n"
    "const bool SERVO_ENABLED[SERVO_COUNT] = CFG_SERVO_ENABLED;\n"
    "const int  SERVO_LYING  [SERVO_COUNT] = CFG_SERVO_LYING;\n"
    "\n"
    "const float         STEP_DEGREES        = CFG_STEP_DEGREES;\n"
    "const unsigned long CAP_CHARGE_DELAY_MS = CFG_CAP_CHARGE_DELAY_MS;\n"
    "const unsigned long BUTTON_DEBOUNCE_MS  = CFG_BUTTON_DEBOUNCE_MS;\n"
    "const unsigned long IDLE_TIMEOUT_MS     = CFG_IDLE_TIMEOUT_MS;"
)
src = patch(src, OLD1, NEW1, "constants block")

# ── 2. Add easing helper + stepIdx before movePairSlow loop ──────────────────
OLD2 = (
    "  float c1 = (s1 >= 0) ? (float)servoAngles[s1] : 0.0f;\n"
    "  float c2 = (s2 >= 0) ? (float)servoAngles[s2] : 0.0f;\n"
    "  bool done1 = (s1 < 0), done2 = (s2 < 0);\n"
    "\n"
    "  // Re-attach if idle-detach fired"
)
NEW2 = (
    "  float c1 = (s1 >= 0) ? (float)servoAngles[s1] : 0.0f;\n"
    "  float c2 = (s2 >= 0) ? (float)servoAngles[s2] : 0.0f;\n"
    "  bool done1 = (s1 < 0), done2 = (s2 < 0);\n"
    "\n"
    "  // Pre-compute total steps for easing (whichever servo travels farther)\n"
    "  int dist1   = (s1 >= 0) ? abs(target1 - (int)c1) : 0;\n"
    "  int dist2   = (s2 >= 0) ? abs(target2 - (int)c2) : 0;\n"
    "  int totalSt = max(dist1, dist2);\n"
    "  int stepIdx = 0;\n"
    "\n"
    "  // Re-attach if idle-detach fired"
)
src = patch(src, OLD2, NEW2, "easing vars in movePairSlow")

# ── 3. Replace fixed delay with eased delay ───────────────────────────────────
OLD3 = "    delayWithPauseCheck(STEP_DELAY_MS);\n  }\n  _lastMotionTime = millis();  // update again after motion completes"
NEW3 = "    delayWithPauseCheck(_easeDelay(stepIdx++, totalSt));\n  }\n  _lastMotionTime = millis();  // update again after motion completes"
src = patch(src, OLD3, NEW3, "eased delay in movePairSlow")

# ── 4. Add _easeDelay function before movePairSlow ────────────────────────────
EASE_FUNC = (
    "\n// Sinusoidal ease-in/out: slow start, fast middle, slow end.\n"
    "// Returns delay [ms] for the given step index out of totalSteps.\n"
    "static int _easeDelay(int step, int totalSteps) {\n"
    "  if (totalSteps <= 1) return CFG_STEP_MIN_DELAY_MS;\n"
    "  float t = (float)step / (float)(totalSteps - 1);\n"
    "  float s = sinf(t * 3.14159f);\n"
    "  return CFG_STEP_MIN_DELAY_MS +\n"
    "         (int)((1.0f - s) * (float)(CFG_STEP_MAX_DELAY_MS - CFG_STEP_MIN_DELAY_MS));\n"
    "}\n"
)
MARKER = "\nvoid movePairSlow("
if EASE_FUNC.strip() not in src:
    src = src.replace(MARKER, EASE_FUNC + MARKER, 1)
    print("OK: _easeDelay function inserted")
else:
    print("SKIP (already done?): _easeDelay function")

# ── 5. Fix startup delay ──────────────────────────────────────────────────────
OLD5 = "      delay(STEP_DELAY_MS);"
NEW5 = "      delay(CFG_STEP_MAX_DELAY_MS);  // slow during startup"
src = patch(src, OLD5, NEW5, "startup delay")

# ── Write ──────────────────────────────────────────────────────────────────────
with open(path, "w", encoding="utf-8") as f:
    f.write(src)
print(f"\nDone. {path}")
