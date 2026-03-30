"""
Workspace: auditable evidence trail for every run.
Each run gets a timestamped directory under workspace/.
"""

import json
import time
from datetime import datetime
from pathlib import Path
from typing import Any


class Workspace:
    def __init__(self, base_dir: str | Path = "workspace"):
        self.base = Path(base_dir)
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        self.run_dir = self.base / f"run_{ts}"
        self.run_dir.mkdir(parents=True, exist_ok=True)
        self.log_path = self.run_dir / "trace.jsonl"
        self._step = 0

    def log(self, role: str, content: Any, meta: dict | None = None) -> None:
        entry = {
            "step": self._step,
            "ts": time.time(),
            "role": role,
            "content": content,
            **(meta or {}),
        }
        with self.log_path.open("a") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        self._step += 1

    def save(self, name: str, content: str, suffix: str = ".txt") -> Path:
        path = self.run_dir / f"{name}{suffix}"
        path.write_text(content, encoding="utf-8")
        return path

    def load_trace(self) -> list[dict]:
        if not self.log_path.exists():
            return []
        return [json.loads(l) for l in self.log_path.read_text().splitlines() if l.strip()]

    def summary_path(self) -> Path:
        return self.run_dir / "summary.md"
