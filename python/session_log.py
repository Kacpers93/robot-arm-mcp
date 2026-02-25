"""session_log.py – append-only JSONL session log, one event per line."""

import json
import time
from pathlib import Path

LOG_FILE = Path(__file__).with_name("session.json")


class SessionLog:
    def __init__(self, path: Path = LOG_FILE):
        self.path = Path(path)

    def log_event(self, action: str, result: dict) -> None:
        """Append one event to the JSONL log file."""
        entry = {
            "ts": round(time.time(), 3),
            "action": action,
            "result": result,
        }
        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry) + "\n")

    def get_last(self, n: int = 10) -> list[dict]:
        """Return the last n logged events."""
        if not self.path.exists():
            return []
        lines = self.path.read_text(encoding="utf-8").splitlines()
        events = []
        for raw in lines[-n:]:
            raw = raw.strip()
            if not raw:
                continue
            try:
                events.append(json.loads(raw))
            except json.JSONDecodeError:
                pass
        return events
