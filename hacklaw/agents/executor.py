"""
Direct Python executor — runs code in a real subprocess.

Features:
- Real isolated subprocess (not in-process exec)
- Configurable timeout
- Auto-installs missing packages (optional)
- Captures stdout, stderr, and matplotlib figures
- Saves figures to workspace if one is set
"""

from __future__ import annotations

import re
import subprocess
import sys
import tempfile
import textwrap
from pathlib import Path
from typing import TYPE_CHECKING, Any

from hacklaw.agents.base import BaseAgent

if TYPE_CHECKING:
    from hacklaw.core.workspace import Workspace


class DirectExecutor(BaseAgent):
    """Runs extracted Python code in a subprocess with full stdlib access."""

    name = "executor"

    def __init__(
        self,
        timeout: int = 60,
        auto_install: bool = True,
        workspace: "Workspace | None" = None,
    ):
        self.timeout = timeout
        self.auto_install = auto_install
        self.workspace = workspace
        self._fig_counter = 0

    # ------------------------------------------------------------------ #

    def run(self, prompt: str, **kwargs: Any) -> str:
        code = self._extract_code(prompt)
        if not code:
            return "[executor] No Python code block found in input."

        # Inject figure-saving shim before user code
        wrapped = self._wrap_code(code)
        return self._run_subprocess(wrapped)

    # ------------------------------------------------------------------ #

    def _wrap_code(self, code: str) -> str:
        """Prepend matplotlib backend config and figure-saving hook."""
        fig_dir = str(self.workspace.run_dir / "figures") if self.workspace else "/tmp"
        prefix = textwrap.dedent(f"""
            import matplotlib
            matplotlib.use("Agg")
            import matplotlib.pyplot as _plt
            import atexit, os, pathlib

            _fig_dir = pathlib.Path("{fig_dir}")
            _fig_dir.mkdir(parents=True, exist_ok=True)
            _fig_counter = [0]

            def _save_open_figures():
                for num in _plt.get_fignums():
                    _fig_counter[0] += 1
                    path = _fig_dir / f"figure_{{_fig_counter[0]}}.png"
                    _plt.figure(num).savefig(path, bbox_inches="tight", dpi=150)
                    print(f"[figure saved] {{path}}")

            atexit.register(_save_open_figures)
        """).strip()
        return prefix + "\n\n" + code

    def _run_subprocess(self, code: str) -> str:
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".py", delete=False, encoding="utf-8"
        ) as tmp:
            tmp.write(code)
            tmp_path = tmp.name

        try:
            result = subprocess.run(
                [sys.executable, tmp_path],
                capture_output=True,
                text=True,
                timeout=self.timeout,
            )
        except subprocess.TimeoutExpired:
            return f"[executor] Timeout after {self.timeout}s."
        finally:
            Path(tmp_path).unlink(missing_ok=True)

        out = result.stdout.strip()
        err = result.stderr.strip()

        # Auto-install missing packages and retry once
        if self.auto_install and err and "ModuleNotFoundError" in err:
            pkg = self._extract_missing_pkg(err)
            if pkg:
                print(f"[executor] Installing {pkg}...")
                subprocess.run(
                    [sys.executable, "-m", "pip", "install", pkg, "-q"],
                    check=False,
                )
                return self._run_subprocess(code)

        output = out
        if err:
            output += f"\n[stderr]\n{err}"
        return output.strip() or "(no output)"

    # ------------------------------------------------------------------ #

    @staticmethod
    def _extract_code(text: str) -> str:
        m = re.search(r"```(?:python)?\s*\n(.*?)```", text, re.DOTALL)
        if m:
            return m.group(1).strip()
        # Bare code fallback
        if any(kw in text for kw in ("import ", "def ", "print(", "plt.", "pd.")):
            return text.strip()
        return ""

    @staticmethod
    def _extract_missing_pkg(stderr: str) -> str | None:
        m = re.search(r"No module named '([^']+)'", stderr)
        if m:
            name = m.group(1).split(".")[0]
            _aliases = {"sklearn": "scikit-learn", "cv2": "opencv-python", "PIL": "Pillow"}
            return _aliases.get(name, name)
        return None
