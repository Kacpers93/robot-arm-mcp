#include "hardware.h"

// ── Pin & config tables ───────────────────────────────────────────────────────
// All values come from include/config_generated.h (auto-generated from
// config/robot_config.py).  Do not hard-code numbers here.

const int  SERVO_PINS   [SERVO_COUNT] = CFG_SERVO_PINS;
const int  SERVO_HOME   [SERVO_COUNT] = CFG_SERVO_HOME;
const int  SERVO_MIN    [SERVO_COUNT] = CFG_SERVO_MIN;
const int  SERVO_MAX    [SERVO_COUNT] = CFG_SERVO_MAX;
const bool SERVO_ENABLED[SERVO_COUNT] = CFG_SERVO_ENABLED;
const int  SERVO_LYING  [SERVO_COUNT] = CFG_SERVO_LYING;

const float         STEP_DEGREES        = CFG_STEP_DEGREES;
const unsigned long BUTTON_DEBOUNCE_MS  = CFG_BUTTON_DEBOUNCE_MS;
const unsigned long IDLE_TIMEOUT_MS     = CFG_IDLE_TIMEOUT_MS;

const int SW_PIN   = CFG_SW_PIN;
const int TRIG_PIN = CFG_TRIG_PIN;
const int ECHO_PIN = CFG_ECHO_PIN;

// ── Runtime state ─────────────────────────────────────────────────────────────
Servo servos[SERVO_COUNT];
int   servoAngles[SERVO_COUNT] = CFG_SERVO_HOME;
bool  isPaused         = false;
int   activeServos[SERVO_COUNT];
int   activeServoCount = 0;

static bool          _lastBtnState  = HIGH;
static unsigned long _lastDebounce  = 0;
static unsigned long _lastMotionTime = 0;  // millis() of last servo movement
static bool          _servosDetached = false;

// ── Init ──────────────────────────────────────────────────────────────────────
void buildActiveServoList() {
  // Only include servos that are physically present (SERVO_ENABLED)
  activeServoCount = 0;
  for (int i = 0; i < SERVO_COUNT; i++)
    if (SERVO_ENABLED[i]) activeServos[activeServoCount++] = i;
}

void setupHardware() {
  pinMode(SW_PIN,   INPUT_PULLUP);
  pinMode(TRIG_PIN, OUTPUT);
  pinMode(ECHO_PIN, INPUT);
  buildActiveServoList();
  detachAllServos();
  softStartupSequence();  // one-by-one gentle rise from lying position
}

// ── Servo helpers ─────────────────────────────────────────────────────────────
void attachServoByIndex(int idx) {
  if (idx < 0 || idx >= SERVO_COUNT) return;
  if (!SERVO_ENABLED[idx]) return;  // physically absent – never attach
  if (!servos[idx].attached()) servos[idx].attach(SERVO_PINS[idx]);
  servos[idx].write(servoAngles[idx]);
}

void attachEnabledServos() {
  for (int i = 0; i < activeServoCount; i++)
    attachServoByIndex(activeServos[i]);
}

void detachAllServos() {
  for (int i = 0; i < SERVO_COUNT; i++)
    if (servos[i].attached()) servos[i].detach();
}

// ── Pause ─────────────────────────────────────────────────────────────────────
static void togglePause() {
  isPaused = !isPaused;
  if (isPaused) {
    detachAllServos();
    Serial.println(F("{\"event\":\"paused\"}"));
  } else {
    detachAllServos();
    attachEnabledServos();
    Serial.println(F("{\"event\":\"resumed\"}"));
  }
}

void handlePauseButton() {
  bool btn = digitalRead(SW_PIN);
  unsigned long now = millis();
  if (_lastBtnState == HIGH && btn == LOW &&
      (now - _lastDebounce) >= BUTTON_DEBOUNCE_MS) {
    _lastDebounce = now;
    togglePause();
  }
  _lastBtnState = btn;
}

void waitWhilePaused() {
  while (isPaused) { handlePauseButton(); delay(10); }
}

void delayWithPauseCheck(unsigned long totalMs) {
  unsigned long start = millis();
  while (millis() - start < totalMs) {
    handlePauseButton();
    waitWhilePaused();
    delay(5);
  }
}

// ── Logging ───────────────────────────────────────────────────────────────────
// Lines starting with '#' are ignored by the Python serial bridge
void logServoAngle(int idx, float angle) {
  static float _last[SERVO_COUNT] = {0};
  if (abs(angle - _last[idx]) >= 5.0f   ||
      (int)angle == SERVO_MIN[idx]       ||
      (int)angle == SERVO_MAX[idx]       ||
      (int)angle == SERVO_HOME[idx]) {
    Serial.print(F("# S"));
    Serial.print(idx + 1);
    Serial.print(' ');
    Serial.println((int)angle);
    _last[idx] = angle;
  }
}

// ── Sinusoidal easing helper ─────────────────────────────────────────────────
// Returns delay in ms for current step, given total steps and current step index.
// Uses a sine curve so motion starts/ends slow and peaks in the middle.
static int _easeDelay(int step, int totalSteps) {
  if (totalSteps <= 1) return CFG_STEP_MIN_DELAY_MS;
  float t = (float)step / (float)(totalSteps - 1);  // 0.0 .. 1.0
  float s = sinf(t * 3.14159f);                     // 0 → 1 → 0 (peak at midpoint)
  return CFG_STEP_MIN_DELAY_MS +
         (int)((1.0f - s) * (float)(CFG_STEP_MAX_DELAY_MS - CFG_STEP_MIN_DELAY_MS));
}

// ── Smooth paired movement ────────────────────────────────────────────────────

void movePairSlow(int s1, int s2, int target1, int target2) {
  // Skip disabled servos silently
  if (s1 >= 0 && !SERVO_ENABLED[s1]) s1 = -1;
  if (s2 >= 0 && !SERVO_ENABLED[s2]) s2 = -1;
  if (s1 < 0 && s2 < 0) return;

  if (s1 >= 0) target1 = constrain(target1, SERVO_MIN[s1], SERVO_MAX[s1]);
  if (s2 >= 0) target2 = constrain(target2, SERVO_MIN[s2], SERVO_MAX[s2]);

  float c1 = (s1 >= 0) ? (float)servoAngles[s1] : 0.0f;
  float c2 = (s2 >= 0) ? (float)servoAngles[s2] : 0.0f;
  bool done1 = (s1 < 0), done2 = (s2 < 0);

  // Pre-compute total steps for easing (use whichever servo travels farther)
  int dist1    = (s1 >= 0) ? abs(target1 - (int)c1) : 0;
  int dist2    = (s2 >= 0) ? abs(target2 - (int)c2) : 0;
  int totalSt  = max(dist1, dist2);
  int stepIdx  = 0;

  // Re-attach if idle-detach fired
  if (_servosDetached) {
    attachEnabledServos();
    _servosDetached = false;
    delay(50);
  }
  _lastMotionTime = millis();

  while (!done1 || !done2) {
    handlePauseButton();
    waitWhilePaused();

    if (!done1) {
      if      (c1 < target1) { c1 += STEP_DEGREES; if (c1 >= target1) { c1 = target1; done1 = true; } }
      else if (c1 > target1) { c1 -= STEP_DEGREES; if (c1 <= target1) { c1 = target1; done1 = true; } }
      else done1 = true;
      servos[s1].write((int)c1);
      servoAngles[s1] = (int)c1;
      logServoAngle(s1, c1);
    }
    if (!done2) {
      if      (c2 < target2) { c2 += STEP_DEGREES; if (c2 >= target2) { c2 = target2; done2 = true; } }
      else if (c2 > target2) { c2 -= STEP_DEGREES; if (c2 <= target2) { c2 = target2; done2 = true; } }
      else done2 = true;
      servos[s2].write((int)c2);
      servoAngles[s2] = (int)c2;
      logServoAngle(s2, c2);
    }
    delayWithPauseCheck(_easeDelay(stepIdx++, totalSt));
  }
  _lastMotionTime = millis();  // update again after motion completes
}

// ── Presets ───────────────────────────────────────────────────────────────────
void goToPreset(const String& name) {
  int pos[5];
  bool found = true;

  //                                          S1   S2   S3  S4    S5
  if      (name == "home")         { int t[]={90,  70,140, 90,  80}; memcpy(pos,t,sizeof(pos)); }
  else if (name == "home_hold")    { int t[]={90,  70,140, 90, 130}; memcpy(pos,t,sizeof(pos)); }
  else if (name == "reach_left")   { int t[]={90, 100, 70, 90,  80}; memcpy(pos,t,sizeof(pos)); }
  else if (name == "reach_center") { int t[]={90, 100, 70, 90,  80}; memcpy(pos,t,sizeof(pos)); }
  else if (name == "reach_right")  { int t[]={90, 100, 70, 90,  80}; memcpy(pos,t,sizeof(pos)); }
  else if (name == "grab")         { int t[]={90, 139, 31, 90, 130}; memcpy(pos,t,sizeof(pos)); }
  else if (name == "release")      { int t[]={90, 100, 70, 90,  80}; memcpy(pos,t,sizeof(pos)); }
  else found = false;

  if (!found) return;
  movePairSlow(0, 1, pos[0], pos[1]);
  movePairSlow(2, 3, pos[2], pos[3]);
  movePairSlow(4, -1, pos[4], pos[4]);
}

// ── moveDelta ─────────────────────────────────────────────────────────────────
bool moveDelta(int deltas[5]) {
  // Validate all joints before moving any
  for (int i = 0; i < SERVO_COUNT; i++) {
    int newA = servoAngles[i] + deltas[i];
    if (newA < SERVO_MIN[i] || newA > SERVO_MAX[i]) return false;
  }
  int t[5];
  for (int i = 0; i < SERVO_COUNT; i++) t[i] = servoAngles[i] + deltas[i];
  movePairSlow(0, 1, t[0], t[1]);
  movePairSlow(2, 3, t[2], t[3]);
  movePairSlow(4, -1, t[4], t[4]);
  return true;
}

// ── Gripper ───────────────────────────────────────────────────────────────────
void setGripper(int angle) {
  angle = constrain(angle, SERVO_MIN[4], SERVO_MAX[4]);
  movePairSlow(4, -1, angle, angle);
}

// ── Soft startup ──────────────────────────────────────────────────────────────
void softStartupSequence() {
  // Attach servos one at a time, starting from their lying/rest angle,
  // smoothly moving each to its home angle before activating the next.
  // This avoids the whole arm jumping at once on power-up.
  for (int i = 0; i < SERVO_COUNT; i++) {
    if (!SERVO_ENABLED[i]) continue;

    // Start at the lying position without jerking
    servoAngles[i] = SERVO_LYING[i];
    servos[i].attach(SERVO_PINS[i]);
    servos[i].write(SERVO_LYING[i]);
    delay(300);  // let it settle before moving

    // Glide smoothly to home
    float cur = (float)SERVO_LYING[i];
    float tgt = (float)SERVO_HOME[i];
    while (abs((int)cur - (int)tgt) > 0) {
      cur += (cur < tgt) ? STEP_DEGREES : -STEP_DEGREES;
      if (abs(cur - tgt) < STEP_DEGREES) cur = tgt;
      servos[i].write((int)cur);
      servoAngles[i] = (int)cur;
      logServoAngle(i, cur);
      delay(CFG_STEP_MAX_DELAY_MS);  // slow during startup
    }
    servoAngles[i] = SERVO_HOME[i];

    Serial.print(F("# startup S"));
    Serial.print(i + 1);
    Serial.println(F(" OK"));
    delay(200);  // brief pause before next servo
  }
  _lastMotionTime  = millis();
  _servosDetached  = false;
}

// ── Idle-detach protection ───────────────────────────────────────────────────
// Called from loop(). After IDLE_TIMEOUT_MS of no movement, cuts PWM to all
// servos so they stop fighting mechanical loads and cooling down.
void checkIdleDetach() {
  if (_servosDetached) return;
  if (isPaused) return;
  if (millis() - _lastMotionTime >= IDLE_TIMEOUT_MS) {
    detachAllServos();
    _servosDetached = true;
    Serial.println(F("{\"event\":\"idle_detach\"}"));
  }
}

#define SONAR_MAX_CM 200

// ── HC-SR04 manual polling (bypasses pulseIn – broken on RA4M1/UNO R4) ───────
long lastUltrasonicPulse_us = 0;

float readUltrasonic() {
  long total_us = 0;
  const unsigned long WAIT_US   = 10000UL;  // 10 ms max wait for echo start
  const unsigned long PULSE_MAX = 30000UL;  // 30 ms max pulse (~5 m)

  for (int i = 0; i < 3; i++) {
    delay(60);  // min 60 ms between pings

    // Trigger pulse
    digitalWrite(TRIG_PIN, LOW);
    delayMicroseconds(4);
    digitalWrite(TRIG_PIN, HIGH);
    delayMicroseconds(10);
    digitalWrite(TRIG_PIN, LOW);

    // Wait for ECHO to go HIGH
    unsigned long t0 = micros();
    while (digitalRead(ECHO_PIN) == LOW) {
      if (micros() - t0 > WAIT_US) goto next;
    }

    {
      // Measure HIGH pulse width
      unsigned long t1 = micros();
      while (digitalRead(ECHO_PIN) == HIGH) {
        if (micros() - t1 > PULSE_MAX) break;
      }
      total_us += (long)(micros() - t1);
    }
    next: ;
  }

  lastUltrasonicPulse_us = total_us / 3;
  return (total_us / 3) * 0.01723f;  // µs → cm
}
