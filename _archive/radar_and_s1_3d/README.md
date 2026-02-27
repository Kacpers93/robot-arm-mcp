# Radar Scan + S1 Dynamiczne — Archiwum

Zarchiwizowane: 2026-02-27

## Co to jest

Dwie funkcjonalności eksperymentalne, które działały, ale wymagały długiego
dopracowywania i nie zawsze były stabilne w warunkach testowych:

### 1. `arm_scan_radar` — automatyczne wykrywanie kąta S1

Narzędzie MCP które przed chwytaniem wykonuje sweep S1 od `s1_start` do `s1_end`,
mierząc sonar przy każdym kroku. Gdy sonar wykryje obiekt (dwa kolejne odczyty
poniżej progu), zatrzymuje sweep i wywołuje `track_object` z właściwym S1.

**Funkcje dodatkowe:**
- `estimate_height=True` — pionowy sondaż S3 (0°→55°) przed sweepem,
  żeby znaleźć wysokość obiektu (podłoga / stół / ręka)
- Early-stop po 2 consecutive hits (zapobiega false positive)
- Zwraca `height_estimate: {s3_used, tier}` w wyniku

**Problem:** Obiekt trzymany w ręce lub umieszczony pod kątem powodował duże
dx przy starcie (>300px). S1 hill-climb potrzebował wielu kroków do konwergencji.

### 2. S1 Hill-Climb w `track_object`

Dynamiczna korekcja boczna S1 podczas `track_object`:
- Co `S1_NUDGE_INTERVAL=15` klatek, jeśli `|dx| > TOL_X_PX`, nudge S1 o ±3°
- Hill-climb: jeśli po nudge `|dx|` wzrosło — flip kierunku
- Freeze S2 gdy `above_cm ≤ 8.0` i `|dx| > 45px` (blisko obiektu, czekaj na S1)

**Problem:** Przy dużym dx startowym (np. S1=67° z radar, dx=401px) S2 freeze
łapał i dopiero po 14 nudgach (42° S1 travel!) dx schodził poniżej progu.
W praktyce działało (trial 17: S1=67°→79°, grabbed=true, sonar=3.7cm) ale
wymagało dużo iteracji i precyzyjnego ustawienia progu freeze.

## Dlaczego zarchiwizowane

Podstawowy use-case — obiekt stoi prosto przed ramieniem, S1=90° — działa
stabilnie i powtarzalnie bez tych funkcji. Radar + S1 3D dodawał złożoność
i punkty awarii proporcjonalnie niezasługujące na zysk w obecnym projekcie.

## Jak przywrócić

1. Skopiować `arm_scan_radar` z `code_snippets.py` do `python/mcp_server.py`
   (przed blokiem `# ── Learning system`)
2. Przywrócić parametry `track_object`: `forward_only`, `s1_target`,
   S1 hill-climb block (patrz `code_snippets.py`)
3. Przywrócić S2 hold condition (patrz `code_snippets.py`)
4. Przywrócić `forward_only` param w `learning_lesson_run`

## Wyniki testowe

| Trial | Metoda | Wynik |
|-------|--------|-------|
| 12 | track_object S1=90 | grabbed ✅ sonar=5.1cm |
| 13 | track_object S1=90 | grabbed ✅ sonar=52cm (held_home=false) |
| 14 | track_object S1=90 lateral | grabbed ✅ sonar=3.8cm held ✅ |
| 15 | radar→track S1=105 | grabbed ✅ sonar=5.1cm held ✅ |
| 16 | radar→track S1=67 | FAIL dx=401 nie zbiegł w 220 krokach |
| 17 | radar→track S1=67 (po fixie) | grabbed ✅ sonar=3.7cm held ✅ |
