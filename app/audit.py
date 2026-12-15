from __future__ import annotations

import json
import time
from pathlib import Path


class AuditLog:
    def __init__(self, log_path: Path) -> None:
        self._log_path = log_path

    def append(self, action: str, detail: str) -> None:
        self._log_path.parent.mkdir(parents=True, exist_ok=True)
        entry = {"ts": int(time.time()), "action": action, "detail": detail}
        with self._log_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, ensure_ascii=False) + "\n")

    def recent(self, limit: int = 100) -> list[dict]:
        if not self._log_path.is_file():
            return []
        lines = self._log_path.read_text(encoding="utf-8").splitlines()
        entries = []
        for line in lines[-limit:]:
            try:
                entries.append(json.loads(line))
            except ValueError:
                continue
        return entries
