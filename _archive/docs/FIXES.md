<!--
╬ ARCHIWUM – historia napraw i zmian (era HSV, 23–24.02.2026) ╝

Cel: chronologiczny zapis wszystkich problemów napotkanych przy budowie systemu
     i ich rozwiązań — refaktor firmware, komunikacja Serial, instalacja Python.

Dlaczego w archiwum:
    Historyczny dokument z fazy przed ArUco i przed wymianą serwa S2.
    Aktualne zmiany są śledzone przez git i opisane w AGENT_HANDOFF.md.
-->

# FIXES & ZMIANY – co było nie tak i co poprawiono

Dokument opisuje wszystkie problemy napotkane podczas budowy systemu i ich rozwiązania.  
Chronologicznie, od refaktoryzacji kodu Arduino po instalację zależności Python.

---

## 1. Refaktoryzacja main.cpp → 4 pliki

### Problem
Cały projekt był w jednym pliku `main.cpp` (260+ linii).  
Zawierał konfigurację, logikę serw, obsługę pauzy, testy ruchów – wszystko razem.  
Nie było możliwości dodania parsera JSON (MCP) bez przepisania wszystkiego.

### Rozwiązanie
Podzielono na 4 pliki `.cpp` + 3 pliki `.h`:

| Stary plik     | Nowe pliki                          |
|----------------|-------------------------------------|
| `main.cpp`     | `hardware.cpp` + `hardware.h`       |
| `main.cpp`     | `logic.cpp` + `logic.h`             |
| `main.cpp`     | `mcp.cpp` + `mcp.h`                 |
| `main.cpp`     | `main.cpp` (tylko setup + loop)     |

Zachowano **całą oryginalną logikę**:
- `movePairSlow()` z obsługą pauzy wewnątrz pętli
- `handlePauseButton()` + `waitWhilePaused()`
- `logServoAngle()` z progiem 5°
- `CAP_CHARGE_DELAY_MS=1500`, `STEP_DEGREES=1.0`, `STEP_DELAY_MS=100`

---

## 2. `SERVO_HOME` dla S2 zmieniono z 90 na 120

### Problem
Oryginalny `main.cpp` miał `S2_HOME=120`. W HARDWARE.md tabela pinout pokazywała HOME=90° dla wszystkich serw poza #2.

### Stan po refaktoryzacji
`hardware.cpp` używa wartości zgodnych z oryginalnym kodem:
```cpp
const int SERVO_HOME[SERVO_COUNT] = {90, 120, 90, 90, 90};
```
HARDWARE.md zachowano bez zmian (ma inne wartości MIN/MAX niż kod – wymagają kalibracji fizycznej).

---

## 3. `logServoAngle()` – usunięto Serial.print z hardware.cpp

### Problem
Brief wymagał: `NO Serial.print inside hardware.cpp (use logServoAngle only)`.  
Oryginalne podejście: `Serial.print` bezpośrednio wszędzie.

### Rozwiązanie
Jedyne `Serial.print` w `hardware.cpp` to wewnątrz `logServoAngle()`.  
Forma: linie zaczynające się od `#` (np. `# S1 95`) – ignorowane przez Python serial bridge.  
`togglePause()` drukuje JSON (`{"event":"paused"}`), żeby Python mógł to odczytać.

---

## 4. Parser JSON musi ignorować linie spoza JSON

### Problem
Arduino podczas ruchu serw wysyła logi w stylu `# S1 95` na Serial.  
Python serial bridge czytał `readline()` i próbował parsować wszystko jako JSON → crash.

### Rozwiązanie (w obu miejscach)

**Arduino `mcp.cpp`:**
```cpp
if (line.charAt(0) == '#') return;   // servo-log lines
if (line.charAt(0) != '{') return;   // inne debug text
```

**Python `serial_bridge.py`:**
```python
if raw.startswith("#"): continue
if not raw.startswith("{"): continue
```

---

## 5. Timeout serial_bridge za krótki

### Problem
Oryginalny brief sugerował 3 sekundy timeout.  
Najdłuższy możliwy ruch: 140° × 100 ms/° = **14 sekund**.  
Z 3 s timeoutem każdy duży ruch zwracałby `{"error":"serial timeout"}`.

### Rozwiązanie
Timeout ustawiony na **15 sekund** w `serial_bridge.py`:
```python
TIMEOUT_S = 15
```

---

## 6. `movePairSlow()` – błąd gdy s1 < 0

### Problem
Oryginalna funkcja miała:
```cpp
float c1 = (float)servoAngles[s1];  // crash gdy s1 = -1 (array[-1])
```

### Rozwiązanie
```cpp
float c1 = (s1 >= 0) ? (float)servoAngles[s1] : 0.0f;
bool done1 = (s1 < 0);  // jeśli s1=-1, done1=true od razu
```

---

## 7. ArduinoJson nie było w platformio.ini

### Problem
`mcp.cpp` i `logic.cpp` używają `#include <ArduinoJson.h>`.  
Biblioteka nie była zadeklarowana w `platformio.ini` → błąd kompilacji.

### Rozwiązanie
Dodano do `platformio.ini`:
```ini
lib_deps = 
    arduino-libraries/Servo@^1.2.2
    bblanchon/ArduinoJson@^6.21.5
```

---

## 8. Instalacja Python – zły interpreter (`pip3` = Xcode Python 3.9)

### Problem
```
pip3 install -r python/requirements.txt
ERROR: Could not find a version that satisfies the requirement mcp
```
`pip3` na tym MacBooku to Python 3.9 z Xcode (pip 21.2.4).  
Pakiet `mcp` wymaga Python ≥ 3.10.

### Rozwiązanie
Zawsze używaj miniconda Python 3.11:
```bash
/Users/spaghetti/miniconda3/bin/pip install -r python/requirements.txt
```

---

## 9. Konflikt numpy/opencv

### Problem
`opencv-python` (najnowszy) wymaga `numpy >= 2.0`.  
`opencv-python-headless==4.9.0.80` (wheel prebuilt) wymaga `numpy < 2`.  
Conda miała numpy 2.2.6 → ImportError przy `import cv2`.

### Dlaczego nie użyto najnowszego opencv
Najnowszy `opencv-python` (4.12) nie ma prebuilt wheel dla macOS x86 Python 3.11 dla tego zestawu zależności – pip próbował kompilować z kodu źródłowego C++ co zajęłoby > 30 min na MacBooku 2015.

### Rozwiązanie
```bash
# usuń obie wersje opencv
pip uninstall opencv-python opencv-python-headless -y
# zainstaluj spójny zestaw
pip install "opencv-python-headless==4.9.0.80" "numpy<2"
```
`requirements.txt` zawiera oba piny:
```
opencv-python-headless==4.9.0.80
numpy<2
```

---

## 10. `mcp.json` – zły interpreter Python

### Problem
Pierwotna wersja `.vscode/mcp.json` używała `"command": "python3"` – to znów Xcode Python 3.9, który nie ma zainstalowanego `mcp`.

### Rozwiązanie
```json
{
  "servers": {
    "robot-arm": {
      "type": "stdio",
      "command": "/Users/spaghetti/miniconda3/bin/python3",
      "args": ["${workspaceFolder}/python/mcp_server.py"],
      "env": { "PYTHONUNBUFFERED": "1" }
    }
  }
}
```

---

## 11. Usunięto MediaPipe

### Problem  
Oryginalny brief wymagał MediaPipe do detekcji obiektów.  
MacBook Pro 2015 (Intel Core i7 quad-core, brak GPU) + macOS Sequoia:  
model EfficientDet-Lite0 potrzebuje pobrania ~50 MB, a runtime MediaPipe na tym sprzęcie działa zbyt wolno dla interaktywnego użycia.

### Rozwiązanie
Zastąpiono **wyłącznie OpenCV HSV** – lekkie, działa lokalnie bez modeli ML, czas detekcji < 100 ms na jednej klatce.

Algorytm w `vision_tool.py`:
1. `VideoCapture(0)` – jedno zdjęcie, natychmiastowy release
2. Konwersja BGR → HSV
3. Maska: H=0–180°, S=0–80, V=0–75 (ciemne obiekty)
4. Morphological open+close (usuwanie szumu)
5. Filtr kształtu: `aspect_ratio = max(w,h)/min(w,h) > 3.5` (podłużny obiekt)
6. Wynik: bounding box + `confidence` proporcjonalne do area×aspect

---

## Stan końcowy – wyniki testów kompilacji/importów

```
[Arduino]  RAM: 11.1% (3640/32768 B)  Flash: 21.1% (55192/262144 B)  ✓
[Python]   cv2 4.9.0 | numpy 1.26.4                                   ✓
[Python]   from mcp.server.fastmcp import FastMCP → FastMCP OK        ✓
[Python]   from mcp_server import mcp → server import OK              ✓
```
