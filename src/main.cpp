#include <Arduino.h>
#include "hardware.h"
#include "logic.h"
#include "mcp.h"

// =============================================================================
//  main.cpp – tylko setup() i loop(), cała logika w hardware/logic/mcp
// =============================================================================

void setup() {
  setupMCP();        // Serial.begin(115200)
  setupHardware();   // piny, serwa, HC-SR04
  logEvent("startup", "ok");
}

void loop() {
  handlePauseButton();
  waitWhilePaused();
  checkIdleDetach();                       // odepnij PWM gdy ramie nie rusza sie
  handleSerial();                          // odbierz i wykonaj komendę JSON
  if (currentMode == AUTO) runAutoLogic(); // co 2 s: sprawdź ultrasonic
  delay(20);
}
