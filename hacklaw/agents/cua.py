"""
CUA — Computer Use Agent.

Uses Claude claude-opus-4-6 with bash + text_editor tools to autonomously
complete tasks on your machine: browse the web, run commands, read/write
files, extract data, fill forms.

Two modes:
  BashCUA     — bash + file tools (headless, fast)
  BrowserCUA  — Playwright browser (web-first, visual)

Example:
    agent = BashCUA()
    result = agent.run("Find the top 3 papers on retinal OCT published this year")

    agent = BrowserCUA()
    result = agent.run("Go to scholar.google.com and search for diabetic macular edema 2024")
"""

from __future__ import annotations

import base64
import json
import os
import subprocess
import tempfile
from pathlib import Path
from typing import Any

import anthropic

from hacklaw.agents.base import BaseAgent

_CUA_MODEL = "claude-opus-4-6"
_BETA = "computer-use-2025-01-24"
_MAX_TOKENS = 4096
_MAX_TURNS = 20


# --------------------------------------------------------------------------- #
# Tool definitions                                                              #
# --------------------------------------------------------------------------- #

_BASH_TOOL: dict = {
    "type": "bash_20250124",
    "name": "bash",
}

_TEXT_EDITOR_TOOL: dict = {
    "type": "text_editor_20250124",
    "name": "str_replace_editor",
}

_COMPUTER_TOOL: dict = {
    "type": "computer_20250124",
    "name": "computer",
    "display_width_px": 1280,
    "display_height_px": 800,
    "display_number": 1,
}


# --------------------------------------------------------------------------- #
# BashCUA — headless, bash + file tools only                                   #
# --------------------------------------------------------------------------- #

class BashCUA(BaseAgent):
    """
    Headless CUA using bash and text_editor tools.
    Best for: running commands, reading files, searching the web via curl/wget,
    processing data, writing reports.
    """

    name = "bash_cua"

    def __init__(
        self,
        system_prompt: str | None = None,
        model: str = _CUA_MODEL,
        max_turns: int = _MAX_TURNS,
        workspace_dir: str | Path = "workspace",
        client: anthropic.Anthropic | None = None,
    ):
        self.model = model
        self.max_turns = max_turns
        self.workspace_dir = Path(workspace_dir)
        self.workspace_dir.mkdir(parents=True, exist_ok=True)
        self.client = client or anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"])
        self.system_prompt = system_prompt or (
            "You are a helpful computer use agent. "
            "Complete the user's goal using bash and file tools. "
            f"Your working directory is {self.workspace_dir.resolve()}. "
            "When searching the web, use curl with appropriate headers. "
            "Be concise and focused. When done, summarize what you accomplished."
        )

    def run(self, goal: str, **kwargs: Any) -> str:
        messages: list[dict] = [{"role": "user", "content": goal}]
        final_output = ""

        for turn in range(self.max_turns):
            response = self.client.beta.messages.create(
                model=self.model,
                max_tokens=_MAX_TOKENS,
                system=self.system_prompt,
                tools=[_BASH_TOOL, _TEXT_EDITOR_TOOL],
                messages=messages,
                betas=[_BETA],
            )

            # Collect assistant message
            messages.append({"role": "assistant", "content": response.content})

            # Check stop reason
            if response.stop_reason == "end_turn":
                # Extract final text
                for block in response.content:
                    if hasattr(block, "text"):
                        final_output = block.text
                break

            if response.stop_reason != "tool_use":
                break

            # Execute tools
            tool_results = []
            for block in response.content:
                if block.type != "tool_use":
                    continue
                result = self._execute_tool(block.name, block.input)
                tool_results.append({
                    "type": "tool_result",
                    "tool_use_id": block.id,
                    "content": result,
                })

            messages.append({"role": "user", "content": tool_results})

        return final_output or "[CUA] Task completed."

    def _execute_tool(self, name: str, inputs: dict) -> str:
        if name == "bash":
            return self._run_bash(inputs.get("command", ""))
        elif name == "str_replace_editor":
            return self._run_editor(inputs)
        return f"[Unknown tool: {name}]"

    def _run_bash(self, command: str) -> str:
        try:
            result = subprocess.run(
                command,
                shell=True,
                capture_output=True,
                text=True,
                timeout=60,
                cwd=str(self.workspace_dir),
            )
            out = result.stdout.strip()
            err = result.stderr.strip()
            output = out
            if err:
                output += f"\n[stderr] {err}"
            return output[:8000] or "(no output)"
        except subprocess.TimeoutExpired:
            return "[bash] Timeout after 60s."
        except Exception as e:
            return f"[bash error] {e}"

    def _run_editor(self, inputs: dict) -> str:
        command = inputs.get("command", "view")
        path = inputs.get("path", "")

        if command == "view":
            try:
                return Path(path).read_text(encoding="utf-8")[:8000]
            except Exception as e:
                return f"[editor] {e}"

        elif command == "create":
            content = inputs.get("file_text", "")
            try:
                p = Path(path)
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(content, encoding="utf-8")
                return f"Created {path}"
            except Exception as e:
                return f"[editor] {e}"

        elif command == "str_replace":
            old = inputs.get("old_str", "")
            new = inputs.get("new_str", "")
            try:
                text = Path(path).read_text(encoding="utf-8")
                text = text.replace(old, new, 1)
                Path(path).write_text(text, encoding="utf-8")
                return f"Replaced in {path}"
            except Exception as e:
                return f"[editor] {e}"

        return f"[editor] Unknown command: {command}"


# --------------------------------------------------------------------------- #
# BrowserCUA — Playwright-based web agent                                      #
# --------------------------------------------------------------------------- #

class BrowserCUA(BaseAgent):
    """
    Browser CUA using Playwright + Claude computer use (screenshot-based).
    Best for: web research, filling forms, extracting structured data from pages,
    interacting with web apps.

    Requires: pip install playwright && playwright install chromium
    """

    name = "browser_cua"

    def __init__(
        self,
        system_prompt: str | None = None,
        model: str = _CUA_MODEL,
        max_turns: int = _MAX_TURNS,
        workspace_dir: str | Path = "workspace",
        headless: bool = True,
        client: anthropic.Anthropic | None = None,
    ):
        self.model = model
        self.max_turns = max_turns
        self.workspace_dir = Path(workspace_dir)
        self.workspace_dir.mkdir(parents=True, exist_ok=True)
        self.headless = headless
        self.client = client or anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"])
        self._browser = None
        self._page = None
        self.system_prompt = system_prompt or (
            "You are a web browser agent. Use the computer tool to interact with the browser. "
            "Navigate, click, type, scroll, and extract information from web pages. "
            "Always take a screenshot first to see the current state. "
            "When done, summarize what you found."
        )

    def run(self, goal: str, start_url: str | None = None, **kwargs: Any) -> str:
        self._setup_browser()
        try:
            if start_url:
                self._page.goto(start_url)
            return self._agent_loop(goal)
        finally:
            self._teardown_browser()

    def _agent_loop(self, goal: str) -> str:
        messages: list[dict] = [{"role": "user", "content": goal}]
        final_output = ""

        for turn in range(self.max_turns):
            response = self.client.beta.messages.create(
                model=self.model,
                max_tokens=_MAX_TOKENS,
                system=self.system_prompt,
                tools=[_COMPUTER_TOOL, _BASH_TOOL],
                messages=messages,
                betas=[_BETA],
            )

            messages.append({"role": "assistant", "content": response.content})

            if response.stop_reason == "end_turn":
                for block in response.content:
                    if hasattr(block, "text"):
                        final_output = block.text
                break

            if response.stop_reason != "tool_use":
                break

            tool_results = []
            for block in response.content:
                if block.type != "tool_use":
                    continue
                if block.name == "computer":
                    result = self._execute_computer(block.input)
                elif block.name == "bash":
                    result = self._run_bash_inline(block.input.get("command", ""))
                else:
                    result = f"[Unknown tool: {block.name}]"
                tool_results.append({
                    "type": "tool_result",
                    "tool_use_id": block.id,
                    "content": result,
                })

            messages.append({"role": "user", "content": tool_results})

        return final_output or "[BrowserCUA] Done."

    def _execute_computer(self, inputs: dict) -> list[dict] | str:
        action = inputs.get("action", "screenshot")

        if action == "screenshot":
            return self._screenshot()
        elif action == "left_click":
            x, y = inputs["coordinate"]
            self._page.mouse.click(x, y)
            return self._screenshot()
        elif action == "double_click":
            x, y = inputs["coordinate"]
            self._page.mouse.dblclick(x, y)
            return self._screenshot()
        elif action == "right_click":
            x, y = inputs["coordinate"]
            self._page.mouse.click(x, y, button="right")
            return self._screenshot()
        elif action == "type":
            self._page.keyboard.type(inputs.get("text", ""))
            return self._screenshot()
        elif action == "key":
            self._page.keyboard.press(inputs.get("key", ""))
            return self._screenshot()
        elif action == "scroll":
            x, y = inputs.get("coordinate", [640, 400])
            delta = inputs.get("scroll_direction", "down")
            amount = inputs.get("scroll_distance", 3)
            dy = amount * 100 * (-1 if delta == "up" else 1)
            self._page.mouse.wheel(0, dy)
            return self._screenshot()
        elif action == "mouse_move":
            x, y = inputs["coordinate"]
            self._page.mouse.move(x, y)
            return "Moved mouse."
        else:
            return f"[browser] Unknown action: {action}"

    def _screenshot(self) -> list[dict]:
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as f:
            path = f.name
        self._page.screenshot(path=path, full_page=False)
        with open(path, "rb") as f:
            data = base64.standard_b64encode(f.read()).decode()
        Path(path).unlink(missing_ok=True)
        return [{"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": data}}]

    def _run_bash_inline(self, command: str) -> str:
        try:
            result = subprocess.run(command, shell=True, capture_output=True, text=True, timeout=30)
            return (result.stdout + result.stderr).strip()[:4000]
        except Exception as e:
            return str(e)

    def _setup_browser(self) -> None:
        try:
            from playwright.sync_api import sync_playwright
        except ImportError as e:
            raise ImportError("Run: pip install playwright && playwright install chromium") from e
        self._pw = sync_playwright().start()
        self._browser = self._pw.chromium.launch(headless=self.headless)
        ctx = self._browser.new_context(viewport={"width": 1280, "height": 800})
        self._page = ctx.new_page()

    def _teardown_browser(self) -> None:
        try:
            if self._browser:
                self._browser.close()
            if hasattr(self, "_pw"):
                self._pw.stop()
        except Exception:
            pass
