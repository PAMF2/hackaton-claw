"""
Persistent memory across runs.

Stores key findings in workspace/memory.md.
Each run can read prior context and append new discoveries.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path


_MEMORY_FILE = "memory.md"
_MAX_MEMORY_CHARS = 6000  # injected into orchestrator prompt


class RunMemory:
    def __init__(self, workspace_base: str | Path = "workspace"):
        self.path = Path(workspace_base) / _MEMORY_FILE
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def load(self) -> str:
        """Return prior memory to inject into prompts."""
        if not self.path.exists():
            return ""
        text = self.path.read_text(encoding="utf-8")
        # Return last N chars to stay within token budget
        if len(text) > _MAX_MEMORY_CHARS:
            text = "...[truncated]\n" + text[-_MAX_MEMORY_CHARS:]
        return text

    def append(self, goal: str, summary: str) -> None:
        """Persist key findings from this run."""
        ts = datetime.now().strftime("%Y-%m-%d %H:%M")
        entry = f"\n\n## [{ts}] {goal[:80]}\n\n{summary[:1500]}\n\n---"
        with self.path.open("a", encoding="utf-8") as f:
            f.write(entry)

    def clear(self) -> None:
        if self.path.exists():
            self.path.unlink()

    def exists(self) -> bool:
        return self.path.exists() and self.path.stat().st_size > 0
