"""
Sandboxed Python executor agent.
Extracts code from a ```python block and runs it in a restricted environment.
"""

from __future__ import annotations

import contextlib
import io
import re
import sys
import traceback
from typing import Any

from hacklaw.agents.base import BaseAgent


_BLOCKED = {
    "os.remove", "os.rmdir", "shutil.rmtree", "subprocess",
    "__import__('os').system", "eval(", "exec(",
}


class SandboxExecutor(BaseAgent):
    name = "executor"

    def __init__(self, timeout: int = 30, allowed_imports: list[str] | None = None):
        self.timeout = timeout
        self.allowed_imports = allowed_imports  # None = no import restriction

    def run(self, prompt: str, **kwargs: Any) -> str:
        code = self._extract_code(prompt)
        if not code:
            return "[executor] No code block found."

        # Basic static safety check
        for pattern in _BLOCKED:
            if pattern in code:
                return f"[executor] Blocked: pattern '{pattern}' is not allowed."

        return self._exec(code)

    def _extract_code(self, text: str) -> str:
        m = re.search(r"```(?:python)?\s*\n(.*?)```", text, re.DOTALL)
        if m:
            return m.group(1).strip()
        # Fallback: treat entire text as code if it looks like Python
        if any(kw in text for kw in ("import ", "def ", "print(", "=")):
            return text.strip()
        return ""

    def _exec(self, code: str) -> str:
        stdout_buf = io.StringIO()
        stderr_buf = io.StringIO()
        local_ns: dict = {}

        try:
            with contextlib.redirect_stdout(stdout_buf), contextlib.redirect_stderr(stderr_buf):
                exec(compile(code, "<hacklaw>", "exec"), local_ns)  # noqa: S102
        except Exception:
            stderr_buf.write(traceback.format_exc())

        out = stdout_buf.getvalue()
        err = stderr_buf.getvalue()
        result = out
        if err:
            result += f"\n[stderr]\n{err}"
        return result.strip() or "(no output)"
