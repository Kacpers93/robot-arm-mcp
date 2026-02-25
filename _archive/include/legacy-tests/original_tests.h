// ╔══════════════════════════════════════════════════════════════╗
// ║ ARCHIWUM – oryginalne testy firmware (przed refaktorem 24.02.2026)   ║
// ║                                                                        ║
// ║ Cel: ręczne testy serw, profilu ruchu, sonaru w jednym pliku .h       ║
// ║      uruchamiane jako standalone sketch na Arduino.                    ║
// ║                                                                        ║
// ║ Dlaczego w archiwum:                                                   ║
// ║   Zastąpione przez python/tools/servo_test.py (interaktywny, przez   ║
// ║   serial) oraz modularny firmware (hardware.cpp / logic.cpp / mcp.cpp) ║
// ╚══════════════════════════════════════════════════════════════╝

#include <Arduino.h>
#include <Servo.h>

// =============================================================================
//  KONFIGURACJA SERW  –  EDYTUJ TYLKO TEN BLOK
// =============================================================================
// --- Tryb pracy ------------------------------------------------------------
// Odkomentuj #define HOLD_POSITION aby serwa TRZYMAŁY pozycję HOME zamiast testować.
// #define HOLD_POSITION
// --- Które serwa testować? ---------------------------------------------------
// Zakomentuj #define aby wyłączyć dane serwo z testów.
#define TEST_SERVO_1   // serwo #1  (pin D5)
#define TEST_SERVO_2   // serwo #2  (pin D6)
#define TEST_SERVO_3   // serwo #3  (pin D9)
#define TEST_SERVO_4   // serwo #4  (pin D10)
#define TEST_SERVO_5   // serwo #5  (pin D11)

// --- Pozycja domowa, minimum i maksimum każdego serwa [stopnie] --------------
//             HOME   MIN   MAX
#define S1_HOME  90
#define S1_MIN   20
#define S1_MAX  160

#define S2_HOME  120
#define S2_MIN   20
#define S2_MAX  160

#define S3_HOME  90
#define S3_MIN   20
#define S3_MAX  160

#define S4_HOME  90
#define S4_MIN   20
#define S4_MAX   160

#define S5_HOME  90
#define S5_MIN   80
#define S5_MAX   150

// =============================================================================
//  KONIEC KONFIGURACJI  –  nie zmieniaj nic poniżej tej linii
// =============================================================================

// Piny serw (indeksy 0..4 = serwo #1..#5)
constexpr int SERVO_COUNT = 5;
const int SERVO_PINS[SERVO_COUNT] = {5, 6, 9, 10, 11};
const int SW_PIN = A2; // joystick switch (awaryjna pauza)

// Tabele parametrów generowane automatycznie z makr powyżej
const int SERVO_HOME[SERVO_COUNT] = { S1_HOME, S2_HOME, S3_HOME, S4_HOME, S5_HOME };
const int SERVO_MIN [SERVO_COUNT] = { S1_MIN,  S2_MIN,  S3_MIN,  S4_MIN,  S5_MIN  };
const int SERVO_MAX [SERVO_COUNT] = { S1_MAX,  S2_MAX,  S3_MAX,  S4_MAX,  S5_MAX  };

// Aktywne serwa (z włączonych #define powyżej)
const bool SERVO_ENABLED[SERVO_COUNT] = {
#ifdef TEST_SERVO_1
  true,
#else
  false,
#endif
#ifdef TEST_SERVO_2
  true,
#else
  false,
#endif
#ifdef TEST_SERVO_3
  true,
#else
  false,
#endif
#ifdef TEST_SERVO_4
  true,
#else
  false,
#endif
#ifdef TEST_SERVO_5
  true,
#else
  false,
#endif
};

const float STEP_DEGREES      = 1.0;
const int   STEP_DELAY_MS     = 100;    // ms / stopień  (100 ms = 10°/s)
const unsigned long CAP_CHARGE_DELAY_MS = 1500;
const unsigned long BUTTON_DEBOUNCE_MS  = 120;

Servo servos[SERVO_COUNT];

// Pozycje startowe – wartości z sekcji konfiguracji powyżej
int servoAngles[SERVO_COUNT] = { S1_HOME, S2_HOME, S3_HOME, S4_HOME, S5_HOME };

bool isPaused = false;
bool lastButtonState = HIGH;
unsigned long lastDebounceTime = 0;
int currentServoUnderTest = -1;

// Zbuduj listę aktywnych serw na podstawie SERVO_ENABLED[]
int activeServos[SERVO_COUNT];
int activeServoCount = 0;

void buildActiveServoList() {
  activeServoCount = 0;
  for (int i = 0; i < SERVO_COUNT; i++) {
    if (SERVO_ENABLED[i]) {
      activeServos[activeServoCount++] = i;
    }
  }
}

// Forward declarations
void detachAllServos();
void attachServoByIndex(int servoIndex);
void attachEnabledServos();
void handlePauseButton();
void waitWhilePaused();
void delayWithPauseCheck(unsigned long totalMs);

void attachServoByIndex(int servoIndex) {
  if (servoIndex < 0 || servoIndex >= SERVO_COUNT) return;
  if (!servos[servoIndex].attached()) {
    servos[servoIndex].attach(SERVO_PINS[servoIndex]);
  }
  servos[servoIndex].write(servoAngles[servoIndex]);
}

void attachEnabledServos() {
  for (int i = 0; i < activeServoCount; i++)
    attachServoByIndex(activeServos[i]);
}

void detachAllServos() {
  for (int i = 0; i < SERVO_COUNT; i++) {
    if (servos[i].attached()) servos[i].detach();
  }
}

void togglePause() {
  isPaused = !isPaused;
  if (isPaused) {
    detachAllServos();
    Serial.println("AWARYJNA PAUZA: serwa wylaczone (detach)");
  } else {
    detachAllServos();
    attachEnabledServos();
    if (currentServoUnderTest >= 0) {
      Serial.print("WZNOWIENIE: testowane serwo #");
      Serial.println(currentServoUnderTest + 1);
    } else {
      Serial.println("WZNOWIENIE: oczekiwanie na kolejny test");
    }
  }
}

void handlePauseButton() {
  bool buttonState = digitalRead(SW_PIN);
  unsigned long now = millis();
  if (lastButtonState == HIGH && buttonState == LOW && (now - lastDebounceTime) >= BUTTON_DEBOUNCE_MS) {
    lastDebounceTime = now;
    togglePause();
  }
  lastButtonState = buttonState;
}

void waitWhilePaused() {
  while (isPaused) {
    handlePauseButton();
    delay(10);
  }
}

void delayWithPauseCheck(unsigned long totalMs) {
  unsigned long start = millis();
  while (millis() - start < totalMs) {
    handlePauseButton();
    waitWhilePaused();
    delay(5);
  }
}

void logServoAngle(int servoIndex, float angle) {
  static float lastLoggedAngle[SERVO_COUNT] = {0};
  if (abs(angle - lastLoggedAngle[servoIndex]) >= 5.0 ||
      (int)angle == SERVO_MIN[servoIndex] ||
      (int)angle == SERVO_MAX[servoIndex] ||
      (int)angle == SERVO_HOME[servoIndex]) {
    Serial.print("Serwo #");
    Serial.print(servoIndex + 1);
    Serial.print(" (D");
    Serial.print(SERVO_PINS[servoIndex]);
    Serial.print(") kat: ");
    Serial.println(angle);
    lastLoggedAngle[servoIndex] = angle;
  }
}

// Zsynchronizowany ruch dwóch serw naraz (s2 = -1 oznacza tylko s1)
void movePairSlow(int s1, int s2, int target1, int target2) {
  if (s1 >= 0) target1 = constrain(target1, SERVO_MIN[s1], SERVO_MAX[s1]);
  if (s2 >= 0) target2 = constrain(target2, SERVO_MIN[s2], SERVO_MAX[s2]);

  float c1 = (float)servoAngles[s1];
  float c2 = (s2 >= 0) ? (float)servoAngles[s2] : 0.0f;
  bool done1 = false, done2 = (s2 < 0);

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
    delayWithPauseCheck(STEP_DELAY_MS);
  }
}

// Test: home -> min -> max -> home  (jedno lub dwa serwa naraz)
void runTest(int s1, int s2) {
  int home1 = SERVO_HOME[s1], min1 = SERVO_MIN[s1], max1 = SERVO_MAX[s1];
  int home2 = (s2 >= 0) ? SERVO_HOME[s2] : home1;
  int min2  = (s2 >= 0) ? SERVO_MIN[s2]  : home1;
  int max2  = (s2 >= 0) ? SERVO_MAX[s2]  : home1;

  if (s2 >= 0) {
    Serial.print(">> Para: serwo #"); Serial.print(s1 + 1);
    Serial.print(" + serwo #"); Serial.println(s2 + 1);
  } else {
    Serial.print(">> Serwo #"); Serial.println(s1 + 1);
  }

  movePairSlow(s1, s2, home1, home2);   // pozycja domowa
  movePairSlow(s1, s2, min1,  min2);    // minimum
  movePairSlow(s1, s2, max1,  max2);    // maksimum
  movePairSlow(s1, s2, home1, home2);   // powrót do domowej

  Serial.println("<< Koniec testu");
}

void setup() {
  Serial.begin(115200);
  pinMode(SW_PIN, INPUT_PULLUP);
  buildActiveServoList();
  detachAllServos();
  attachEnabledServos();

  Serial.println("=== Test serw ===");
  Serial.print("Aktywne serwa: ");
  for (int i = 0; i < activeServoCount; i++) {
    Serial.print("#"); Serial.print(activeServos[i] + 1);
    if (i < activeServoCount - 1) Serial.print(", ");
  }
  Serial.println();
  Serial.println("Klik joysticka: awaryjna pauza/wznowienie");
  Serial.println();
}

void loop() {
  handlePauseButton();
  waitWhilePaused();

#ifdef HOLD_POSITION
  // Tryb trzymania pozycji: serwa stoją nieruchomo w pozycji HOME
  for (int i = 0; i < activeServoCount; i++) {
    int s = activeServos[i];
    servos[s].write(SERVO_HOME[s]);
    servoAngles[s] = SERVO_HOME[s];
  }
  Serial.println("HOLD_POSITION: serwa trzymaja pozycje HOME");
  delayWithPauseCheck(1000);
#else
  // Testuj każde aktywne serwo osobno (jedno po drugim)
  for (int i = 0; i < activeServoCount; i++) {
    int s = activeServos[i];

    Serial.print("Ladowanie kondensatorow, serwo #"); Serial.println(s + 1);
    delayWithPauseCheck(CAP_CHARGE_DELAY_MS);

    currentServoUnderTest = s;
    detachAllServos();
    attachEnabledServos();
    runTest(s, -1);
    delayWithPauseCheck(300);
  }

  currentServoUnderTest = -1;
  detachAllServos();
  attachEnabledServos();
  Serial.println("Koniec cyklu, restart...");
#endif
}