"""Callback protocol for real-time engine events."""
from __future__ import annotations
from dataclasses import dataclass, field
from typing import Callable


@dataclass
class EngineCallback:
    on_agent_start: Callable[[str], None] | None = None        # role
    on_agent_token: Callable[[str, str], None] | None = None   # role, token
    on_agent_end: Callable[[str, str], None] | None = None     # role, full_text
    on_plan: Callable[[list[str]], None] | None = None         # steps
    on_step_start: Callable[[int, str], None] | None = None    # step_id, desc
    on_step_end: Callable[[int, bool], None] | None = None     # step_id, passed
    on_replan: Callable[[int, str], None] | None = None        # step_id, new_desc

    def agent_start(self, role: str) -> None:
        if self.on_agent_start:
            self.on_agent_start(role)

    def agent_token(self, role: str, token: str) -> None:
        if self.on_agent_token:
            self.on_agent_token(role, token)

    def agent_end(self, role: str, text: str) -> None:
        if self.on_agent_end:
            self.on_agent_end(role, text)

    def plan_ready(self, steps: list[str]) -> None:
        if self.on_plan:
            self.on_plan(steps)

    def step_start(self, step_id: int, desc: str) -> None:
        if self.on_step_start:
            self.on_step_start(step_id, desc)

    def step_end(self, step_id: int, passed: bool) -> None:
        if self.on_step_end:
            self.on_step_end(step_id, passed)

    def replan(self, step_id: int, new_desc: str) -> None:
        if self.on_replan:
            self.on_replan(step_id, new_desc)
