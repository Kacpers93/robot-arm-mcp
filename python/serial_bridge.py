"""serial_bridge.py – JSON ↔ Serial communication with Arduino."""

import json
import time
from glob import glob
import serial


class SerialBridge:
    """Send JSON commands to Arduino and receive JSON responses."""

    TIMEOUT_S = 15  # generous – worst case movement = 140° × 100 ms/° = 14 s

    def __init__(self, port=None, baud: int = 115200):
        if port is None:
            all_ports = sorted(glob("/dev/cu.usbmodem*"))
            # UNO R4 WiFi exposes two ports per session; after firmware upload
            # the MAC-derived long-hex port may become the active sketch port.
            # Try short-suffix ports first (numeric ≤8 chars), then fall back
            # to all ports – attempting each until one opens successfully.
            def _is_sketch_port(p: str) -> bool:
                suffix = p.split("usbmodem")[-1]
                return len(suffix) <= 8

            preferred = [p for p in all_ports if _is_sketch_port(p)]
            candidates = preferred + [p for p in all_ports if p not in preferred]
            if not candidates:
                raise IOError(
                    "Arduino not found. Connect USB and check the port."
                )
            # Try each candidate; skip ports that are not yet configured
            port = None
            for p in candidates:
                try:
                    serial.Serial(p, baud, timeout=0.1).close()
                    port = p
                    break
                except serial.SerialException:
                    continue
            if port is None:
                raise IOError(
                    f"No responsive Arduino port found among: {candidates}"
                )
        self.port = port
        self.ser = serial.Serial(port, baud, timeout=1)
        time.sleep(2)  # wait for Arduino to reset after opening port
        self.ser.reset_input_buffer()

    def send_command(self, cmd_dict: dict) -> dict:
        """Serialise cmd_dict to JSON, send, wait for a JSON response line."""
        line = json.dumps(cmd_dict) + "\n"
        self.ser.write(line.encode())

        deadline = time.time() + self.TIMEOUT_S
        while time.time() < deadline:
            raw = self.ser.readline().decode(errors="replace").strip()
            if not raw:
                continue
            if raw.startswith("#"):
                continue  # servo-angle log lines – skip
            if not raw.startswith("{"):
                continue  # other debug text – skip
            try:
                return json.loads(raw)
            except json.JSONDecodeError:
                continue

        return {"error": "serial timeout"}

    def close(self):
        if self.ser.is_open:
            self.ser.close()
