#pragma once

void setupMCP();       // Serial.begin(115200)
void handleSerial();   // read one JSON line, dispatch command, send response
