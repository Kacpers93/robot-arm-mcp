// ┌─────────────────────────────────────────────────────────────────────────┐
// │  include/config_generated.h  –  AUTO-GENERATED  –  NIE EDYTUJ RĘCZNIE │
// │  Edytuj config/robot_config.py i zrób rebuild (lub: python3 scripts/   │
// │  gen_config.py)                                                         │
// └─────────────────────────────────────────────────────────────────────────┘
#pragma once

// ─── Liczba serw ──────────────────────────────────────────────────────────────
#define CFG_SERVO_COUNT  5

// ─── Piny Arduino [S1..S5] ────────────────────────────────────────────────────
#define CFG_SERVO_PINS     {5, 6, 9, 10, 11}

// ─── Obecność serw (false = brak silnika) ────────────────────────────────────
#define CFG_SERVO_ENABLED  {true, true, true, false, true}

// ─── Kąty [°]: HOME, MIN, MAX, LYING ─────────────────────────────────────────
#define CFG_SERVO_HOME     {90, 60, 50, 90, 85}
#define CFG_SERVO_MIN      {20, 10, 10, 20, 85}
#define CFG_SERVO_MAX      {160, 170, 180, 160, 135}
#define CFG_SERVO_LYING    {90, 10, 50, 90, 85}

// ─── Chwytak (skróty) ─────────────────────────────────────────────────────────
#define CFG_GRIPPER_IDX     4
#define CFG_GRIPPER_OPEN    85
#define CFG_GRIPPER_CLOSED  135

// ─── Profil ruchu (sinusoidalny ease-in/out) ──────────────────────────────────
#define CFG_STEP_DEGREES       1.0f
#define CFG_STEP_MIN_DELAY_MS  8
#define CFG_STEP_MAX_DELAY_MS  25

// ─── Timing i ochrona ─────────────────────────────────────────────────────────
#define CFG_BUTTON_DEBOUNCE_MS   120UL
#define CFG_IDLE_TIMEOUT_MS      8000UL

// ─── Piny czujników ───────────────────────────────────────────────────────────
#define CFG_SW_PIN    A2
#define CFG_TRIG_PIN  8
#define CFG_ECHO_PIN  12

