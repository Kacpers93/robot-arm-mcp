# Struktura projektu – Robot Arm

---

## Pliki główne (root)

| Plik | Opis |
|------|------|
| `README.md` | Ogólny opis systemu, architektura, hardware, presety, komendy |
| `AGENT_HANDOFF.md` | Dokumentacja operacyjna dla agenta MCP — algorytmy, parametry, diagnostyka |
| `HARDWARE.md` | Schemat zasilania, pinout Arduino, kondensatory, okablowanie |
| `STRUCTURE.md` | Ten plik — mapa projektu |
| `platformio.ini` | Konfiguracja PlatformIO (płytka `uno_r4_wifi`, port, flagi) |
| `Robot_arm.code-workspace` | Plik workspace VS Code (otwiera projekt z odpowiednimi ustawieniami) |
| `.gitignore` | Ignorowane pliki (`.pio/`, `__pycache__/`, `.venv/` itp.) |

---

## `src/` — firmware Arduino (C++)

| Plik | Opis |
|------|------|
| `main.cpp` | `setup()` + `loop()` — punkt wejścia firmware (~20 linii) |
| `hardware.cpp` | Inicjalizacja serw, HC-SR04, ruch krok-po-kroku z ease-in/out, idle-detach, soft startup |
| `logic.cpp` | Stan maszyny, presety (`home`, `home_hold`, `reach_center` …), JSON statusu |
| `mcp.cpp` | Parser komend JSON ze Seriala, dyspozycja do hardware/logic |

---

## `include/` — nagłówki C++

| Plik | Opis |
|------|------|
| `hardware.h` | Deklaracje funkcji i stałych sprzętowych |
| `logic.h` | Deklaracje stanów i presetów |
| `mcp.h` | Deklaracje parsera JSON |
| `config_generated.h` | **Auto-generowany** z `robot_config.py` przez `scripts/gen_config.py` — nie edytuj ręcznie |
| `README` | Krótka nota (PlatformIO wymaga tego pliku) |

---

## `python/` — serwer MCP i narzędzia Python

| Plik | Opis |
|------|------|
| `mcp_server.py` | **Główny serwer MCP** — 17 narzędzi (FastMCP, stdio); `track_object`, `grab_object`, `learning_lesson_run`, `preset_go` i in. |
| `vision_tool.py` | Wizja komputerowa — ArUco (DICT_ARUCO_ORIGINAL), `PenTracker` (wątek tła), `MJPEGServer` (port 5800) |
| `serial_bridge.py` | Komunikacja JSON ↔ Serial z Arduino; auto-detekcja portu USB |
| `session_log.py` | Logger eventów → `session.json` (JSONL) |
| `config.py` | Re-eksport wszystkich parametrów z `config/robot_config.py`; importuj stąd w skryptach Python |
| `requirements.txt` | Zależności Python (`mcp[cli]`, `pyserial`, `opencv-python`, `numpy`) |
| `session.json` | Runtime log eventów (JSONL); czyszczony ręcznie |
| `learning_model.json` | **Model uczenia** — historia udanych prób, parametry grabowania (model_size=7 po 27.02.2026) |
| `learning_pending.json` | Stan oczekujący potwierdzenia lekcji; zerowany po `learning_lesson_confirm()` |

### `python/tools/` — narzędzia diagnostyczne

| Plik | Opis |
|------|------|
| `aruco_test.py` | Live podgląd detekcji markerów ArUco z kamery (q=quit, s=save, +/-=brightness) |
| `calibrate.py` | Kalibracja krzywej zasięgu grippera — sweep S2 + zapis ID=3/ID=4 x-pozycji do `aruco_calibration.json` |
| `servo_test.py` | Interaktywny tester serw — ręczne pozycjonowanie, sweep, kalibracja kątów |

---

## `config/` — konfiguracja parametrów

| Plik | Opis |
|------|------|
| `robot_config.py` | **Jedyne miejsce parametrów** — limity serw, prędkości, parametry wizji, `TRACK_S2_START`, `GRAB_S3_LOWER` itd. Generuje `config_generated.h` dla firmware. |
| `aruco_calibration.json` | Krzywa kalibracyjna grippera — 24 punkty `S2 → x_grippera` z sesji kalibracyjnej; używana przez `track_object` do interpolacji gdy ID=3 niewidoczny |

---

## `scripts/` — skrypty pomocnicze

| Plik | Opis |
|------|------|
| `gen_config.py` | Czyta `config/robot_config.py` → generuje `include/config_generated.h` (uruchamiany przed kompilacją firmware) |

---

## `lib/` — biblioteki PlatformIO

Pusty folder wymagany przez PlatformIO dla lokalnych bibliotek. Projekt nie używa zewnętrznych lib poza standard Arduino.

---

## `test/` — testy PlatformIO

Pusty folder wymagany przez PlatformIO. Testy manualne realizowane przez `python/tools/servo_test.py`.

---

## `_archive/` — archiwum (nie używane w bieżącym projekcie)

| Ścieżka | Opis |
|---------|------|
| `_write_vision_tool.py` | Jednorazowy skrypt który przepisał `vision_tool.py` do ArUco (wykonany 25.02.2026) |
| `_write_calibrate.py` | Jednorazowy skrypt który wygenerował `calibrate.py` (wykonany 25.02.2026) |
| `patch_hardware_cpp.py` | Jednorazowy skrypt migracyjny `hardware.cpp` → makra CFG_ (wykonany 24.02.2026) |
| `robot_config_hsv_legacy.py` | Usunięte stałe HSV z `robot_config.py` — historyczna referencja |
| `markers/` | Wygenerowane PNG markerów ArUco ID=0–4 (referencja do druku) |
| `docs/FIXES.md` | Historia bugfixów z fazy HSV (23–24.02.2026) |
| `docs/README.md` | Stara dokumentacja z ery HSV przed przepisaniem na ArUco |
| `include/legacy-tests/` | Stare testy C++ z poprzednich wersji firmware |
| `python/approach_sequence.py` | Stary skrypt kalibracyjny (HSV era) — zastąpiony przez `calibrate.py` |
| `python/calibrate_arm.py` | Stary interaktywny kalibracyjny (HSV era) — zastąpiony przez `calibrate.py` |
| `python/vision_preview.py` | Stary debug wizji HSV — crashuje, zastąpiony przez `aruco_test.py` |
| `python/generate_markers.py` | Generator PNG markerów — jednorazowy, cel osiągnięty |
| `radar_and_s1_3d/README.md` | Archiwum — dokumentacja usuniętego radaru + dynamicznej korekcji S1 (27.02.2026) |
| `radar_and_s1_3d/code_snippets.py` | Archiwum — pełny kod `arm_scan_radar` + instrukcja przywrócenia S1 hill-climb |

---

## `.vscode/` — konfiguracja VS Code

Ustawienia edytora, konfiguracja MCP server (`mcp.json`), launch configs. Nie edytować ręcznie — zarządzane przez VS Code.
