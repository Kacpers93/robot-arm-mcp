#pragma once
#include <Arduino.h>
#include <Servo.h>
#include "config_generated.h"  // AUTO-GENERATED from config/robot_config.py

// ── Constants ─────────────────────────────────────────────────────────────────
constexpr int SERVO_COUNT = 5;

extern const int           SERVO_PINS[SERVO_COUNT];
extern const int           SERVO_HOME[SERVO_COUNT];
extern const int           SERVO_MIN [SERVO_COUNT];
extern const int           SERVO_MAX [SERVO_COUNT];
extern const bool          SERVO_ENABLED[SERVO_COUNT];  // false = physically absent
extern const int           SERVO_LYING  [SERVO_COUNT];  // resting angles (power-off / lying flat)

extern const float         STEP_DEGREES;
// (STEP_MIN_DELAY_MS / STEP_MAX_DELAY_MS są #define w config_generated.h)
extern const unsigned long BUTTON_DEBOUNCE_MS;
extern const unsigned long IDLE_TIMEOUT_MS;  // auto-detach after this many ms idle

extern const int SW_PIN;    // A2  – joystick (awaryjna pauza)
extern const int TRIG_PIN;  // D8  – HC-SR04 trigger
extern const int ECHO_PIN;  // D12 – HC-SR04 echo

// ── Runtime state (shared with logic/mcp) ────────────────────────────────────
extern Servo servos[SERVO_COUNT];
extern int   servoAngles[SERVO_COUNT];
extern bool  isPaused;
extern int   activeServos[SERVO_COUNT];
extern int   activeServoCount;

// ── Init ──────────────────────────────────────────────────────────────────────
void setupHardware();
void buildActiveServoList();
void softStartupSequence();  // attach servos one-by-one from SERVO_LYING → SERVO_HOME
// ── Servo helpers ─────────────────────────────────────────────────────────────
void attachServoByIndex(int idx);
void attachEnabledServos();
void detachAllServos();
// ── Idle-detach protection ───────────────────────────────────────────────────
void checkIdleDetach();
// ── Pause / timing ────────────────────────────────────────────────────────────
void handlePauseButton();
void waitWhilePaused();
void delayWithPauseCheck(unsigned long ms);

// ── Motion ────────────────────────────────────────────────────────────────────
void  logServoAngle(int idx, float angle);
void  movePairSlow(int s1, int s2, int target1, int target2);
void  goToPreset(const String& name);
bool  moveDelta(int deltas[5]);
void  setGripper(int angle);

// ── Sensors ───────────────────────────────────────────────────────────────────
float readUltrasonic();
extern long lastUltrasonicPulse_us;   // returns average of 3 readings in cm
