"""
Archwizowane fragmenty kodu — Radar + S1 Hill-Climb
Wyciągnięte z python/mcp_server.py 2026-02-27

Aby przywrócić: patrz README.md w tym folderze.
"""

# ═══════════════════════════════════════════════════════════════════════════════
# FRAGMENT 1: arm_scan_radar — MCP tool
# Wstawić w mcp_server.py przed blokiem "# ── Learning system"
# ═══════════════════════════════════════════════════════════════════════════════

# ── Radar scan ───────────────────────────────────────────────────────────────

@mcp.tool()
def arm_scan_radar(
    s1_start: int = 65,
    s1_end: int = 125,
    step_deg: int = 2,
    s2_scan: int = 55,
    s3_scan: int = 5,
    radar_threshold_cm: float = 18.0,
    grab_after: bool = True,
    estimate_height: bool = True,
) -> str:
    """
    Radar scan: obraca S1 od s1_start do s1_end mierząc sonar przy każdym kroku.
    S3=s3_scan (blisko podłogi, sonar skierowany do przodu/dół),
    S2=s2_scan (wysięg ramienia).
    Szuka nagłego zmniejszenia odległości — to sygnał że obiekt jest w zasięgu.
    Jeśli grab_after=True i znaleziono obiekt, wywołuje track_object z S1 na
    znalezionej pozycji.

    estimate_height=True: przed głównym sweepem wykonuje pionowy sondaż
    przy S1=center, S2=s2_scan, S3 od 0→55°  → wybiera S3 z minimalnym sonar
    i używa go zamiast s3_scan.
    """
    import time

    # S3 levels for height probe: low (floor) → high (hand-held)
    HEIGHT_PROBE_S3_STEPS = list(range(0, 60, 5))   # [0, 5, 10, ..., 55]
    HEIGHT_PROBE_S1 = (s1_start + s1_end) // 2      # center of sweep

    log_entries: list[str] = []

    # Move to scan start position
    pos = json.loads(_call({"cmd": "status"})).get("positions", [90, 90, 60, 90, 85])
    cur_s1, cur_s2, cur_s3 = int(pos[0]), int(pos[1]), int(pos[2])

    # Open gripper
    _call({"cmd": "gripper_set", "angle": GRIPPER_OPEN})
    time.sleep(0.2)

    # ── Height estimation probe ────────────────────────────────────────────────
    estimated_s3 = s3_scan  # default if probe finds nothing
    if estimate_height:
        log_entries.append(f"HEIGHT PROBE: S1={HEIGHT_PROBE_S1} S2={s2_scan}, sweeping S3 {HEIGHT_PROBE_S3_STEPS[0]}→{HEIGHT_PROBE_S3_STEPS[-1]}°")
        # Move to center S1, s2_scan, lowest S3
        dh1 = HEIGHT_PROBE_S1 - cur_s1
        dh2 = s2_scan - cur_s2
        dh3 = HEIGHT_PROBE_S3_STEPS[0] - cur_s3
        _call({"cmd": "move_delta", "d": [dh1, dh2, dh3, 0, 0]})
        cur_s1, cur_s2, cur_s3 = HEIGHT_PROBE_S1, s2_scan, HEIGHT_PROBE_S3_STEPS[0]
        time.sleep(0.5)

        probe_results: list[tuple[int, float]] = []
        best_probe_dist = 999.0
        best_probe_s3 = HEIGHT_PROBE_S3_STEPS[0]

        for s3_step in HEIGHT_PROBE_S3_STEPS:
            # Move to this S3
            ds3 = s3_step - cur_s3
            if ds3 != 0:
                _call({"cmd": "move_delta", "d": [0, 0, ds3, 0, 0]})
                cur_s3 = s3_step
                time.sleep(0.18)

            # Read sonar (3 readings)
            readings = []
            for _ in range(3):
                r = json.loads(_call({"cmd": "ultrasonic"})).get("distance_cm", 999)
                eff = r - SONAR_OFFSET_CM
                if eff > 0:
                    readings.append(eff)
                time.sleep(0.04)
            dist = min(readings) if readings else 999.0
            probe_results.append((s3_step, dist))
            log_entries.append(f"  height probe S3={s3_step:2d}° → {dist:5.1f}cm")

            if dist < best_probe_dist:
                best_probe_dist = dist
                best_probe_s3 = s3_step

        if best_probe_dist < 999.0:
            estimated_s3 = best_probe_s3
            tier = ("floor" if estimated_s3 <= 10 else
                    "table" if estimated_s3 <= 25 else
                    "hand-held")
            log_entries.append(
                f"HEIGHT ESTIMATE: S3={estimated_s3}° dist={best_probe_dist:.1f}cm tier={tier}")
        else:
            log_entries.append(f"HEIGHT PROBE: no object detected, using default S3={s3_scan}")

        # Use estimated_s3 for the main sweep
        s3_scan = estimated_s3
    # ──────────────────────────────────────────────────────────────────────────

    # Move to scan start
    d1 = s1_start - cur_s1
    d2 = s2_scan  - cur_s2
    d3 = s3_scan  - cur_s3
    if d1 != 0 or d2 != 0 or d3 != 0:
        _call({"cmd": "move_delta", "d": [d1, d2, d3, 0, 0]})
    cur_s1 = s1_start
    time.sleep(0.6)

    # Sweep S1, read sonar at each step — early-stop on 2 consecutive hits below threshold
    scan_results: list[tuple[int, float]] = []
    best_s1: int | None = None
    best_dist: float = 999.0
    consec_hits = 0          # consecutive steps below threshold
    s1 = s1_start
    while s1 <= s1_end:
        readings = []
        for _ in range(4):
            r = json.loads(_call({"cmd": "ultrasonic"})).get("distance_cm", 999)
            eff = r - SONAR_OFFSET_CM
            if eff > 0:
                readings.append(eff)
            time.sleep(0.04)
        dist = min(readings) if readings else 999.0
        scan_results.append((s1, dist))
        log_entries.append(f"S1={s1:3d}° sonar={dist:5.1f}cm")

        if dist <= radar_threshold_cm:
            consec_hits += 1
            if consec_hits >= 2:
                # Two consecutive hits — confident object detected, stop scan
                best_s1  = s1
                best_dist = dist
                cur_s1   = s1
                log_entries.append(f"EARLY STOP at S1={s1}° dist={dist:.1f}cm — 2 consec hits!")
                break
        else:
            consec_hits = 0  # reset on non-hit

        next_s1 = s1 + step_deg
        if next_s1 <= s1_end:
            _call({"cmd": "move_delta", "d": [step_deg, 0, 0, 0, 0]})
            cur_s1 = next_s1
            time.sleep(0.18)
        s1 = next_s1

    height_tier = ("floor" if estimated_s3 <= 10 else
                   "table" if estimated_s3 <= 25 else
                   "hand-held")
    height_info = {"s3_used": estimated_s3, "tier": height_tier}

    if best_s1 is None:
        _call({"cmd": "preset_go", "name": "home"})
        return json.dumps({
            "ok": False,
            "reason": f"no object found below {radar_threshold_cm}cm in sweep {s1_start}-{s1_end}°",
            "height_estimate": height_info,
            "scan": scan_results,
            "log": log_entries,
        })

    log_entries.append(f"Best angle: S1={best_s1}° dist={best_dist:.1f}cm")

    if not grab_after:
        return json.dumps({
            "ok": True,
            "best_s1": best_s1,
            "best_dist_cm": best_dist,
            "height_estimate": height_info,
            "scan": scan_results,
            "log": log_entries,
        })

    # Already at best_s1 — trigger track_object immediately (no extra move)
    log_entries.append(f"Triggering track_object from S1={best_s1}")

    grab_result = json.loads(track_object(s1_target=best_s1))
    grab_result["radar_best_s1"]      = best_s1
    grab_result["radar_best_dist_cm"] = best_dist
    grab_result["radar_scan"]         = scan_results
    grab_result["radar_log"]          = log_entries
    grab_result["height_estimate"]    = height_info
    return json.dumps(grab_result)


# ═══════════════════════════════════════════════════════════════════════════════
# FRAGMENT 2: track_object — parametry i stałe do przywrócenia
# ═══════════════════════════════════════════════════════════════════════════════

# Sygnatura (zamiast obecnej bez tych parametrów):
# def track_object(forward_only: bool = False, max_iterations: int = 220, s1_target: int = 90) -> str:

# Stałe wewnątrz funkcji (dodać po TOL_Y_FRAC):
#     S1_STEP           = AIM_STEP_DEG     # 3° per S1 nudge
#     S1_LAT_TOL_MM     = 20.0             # lateral tolerance before S1 acts
#     S1_NUDGE_INTERVAL = 15               # frames between S1 nudges

# Inicjalizacja zmiennych pętli (dodać razem z innymi):
#     s1_nudge_sign   = 0             # +1 or -1 — learned from dx response (0 = not yet set)
#     last_dx_abs     = 9999          # |dx| after last S1 nudge, for hill-climbing
#     last_sonar_s1   = 999.0
#     s1_nudge_count  = 0

# Inicjalizacja pozycji (zamiast `d1 = 90 - current_s1`):
#     d1 = s1_target - current_s1

# ── S1 lateral correction: dx hill-climb ──────────────────────────────────────
# Wstawić PO logu kroku a PRZED grab check w pętli for i in range(max_iterations):
#
#     if not forward_only and abs(dx) > TOL_X_PX and i % S1_NUDGE_INTERVAL == 0 and i > 0:
#         if s1_nudge_count == 0:
#             s1_nudge_sign = int(math.copysign(1, dx))
#         else:
#             if abs(dx) >= last_dx_abs:
#                 s1_nudge_sign *= -1
#         last_dx_abs = abs(dx)
#         s1_delta = s1_nudge_sign * S1_STEP
#         if 20 <= current_s1 + s1_delta <= 160:
#             _call({"cmd": "move_delta", "d": [s1_delta, 0, 0, 0, 0]})
#             current_s1 += s1_delta
#             s1_nudge_count += 1
#             log_entries.append(
#                 f"[{i}] S1 dx-nudge {s1_delta:+d}° (dx={dx:+d}px last_dx={last_dx_abs:+d} sign={s1_nudge_sign:+d})")
#             time.sleep(0.15)

# ── S2 hold condition ─────────────────────────────────────────────────────────
# Wstawić NA POCZĄTKU bloku "# ── S2 control (reach / horizontal)" gdy dx > TOL_X_PX:
#
#     # Final approach: freeze S2 only when very close to object (above ≤ 8cm)
#     # and still laterally misaligned — let S1 hill-climb converge first.
#     if current_s2 < 50 and above_cm <= 8.0 and abs(dx) > TOL_X_PX * 1.5:
#         log_entries.append(
#             f"[{i}] S2 hold — lateral dx={dx:+d}px > {TOL_X_PX*1.5:.0f}px, waiting S1 hill-climb")
#         continue

# ── learning_lesson_run ───────────────────────────────────────────────────────
# Przywrócić forward_only param:
# def learning_lesson_run(forward_only: bool = False) -> str:
#     ...
#     run_result = json.loads(track_object(forward_only=forward_only))
