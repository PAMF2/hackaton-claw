"""
Claude-backed agent with streaming and structured plan output.
"""
from __future__ import annotations

import os
from typing import Any, Iterator, TYPE_CHECKING

import anthropic

from hacklaw.agents.base import BaseAgent

if TYPE_CHECKING:
    from hacklaw.core.callback import EngineCallback

_DEFAULT_MODEL = "claude-sonnet-4-6"

# ── Structured plan tool ───────────────────────────────────────────────────
_PLAN_TOOL: dict = {
    "name": "submit_plan",
    "description": "Submit the analysis plan as a structured list of steps.",
    "input_schema": {
        "type": "object",
        "properties": {
            "steps": {
                "type": "array",
                "items": {"type": "string", "minLength": 10},
                "minItems": 1,
                "maxItems": 12,
                "description": "Clear, executable, numbered analysis steps.",
            }
        },
        "required": ["steps"],
    },
}


class ClaudeAgent(BaseAgent):
    def __init__(
        self,
        name: str,
        system_prompt: str,
        model: str = _DEFAULT_MODEL,
        max_tokens: int = 4096,
        temperature: float = 0.3,
        client: anthropic.Anthropic | None = None,
    ):
        self.name = name
        self.system_prompt = system_prompt
        self.model = model
        self.max_tokens = max_tokens
        self.temperature = temperature
        self.client = client or anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"])

    # ── Non-streaming ──────────────────────────────────────────────────────

    def run(self, prompt: str, **kwargs: Any) -> str:
        response = self.client.messages.create(
            model=self.model,
            max_tokens=self.max_tokens,
            system=self.system_prompt,
            messages=[{"role": "user", "content": prompt}],
        )
        return response.content[0].text

    # ── Streaming ──────────────────────────────────────────────────────────

    def stream(self, prompt: str, callback: "EngineCallback | None" = None) -> str:
        """Stream response tokens, optionally firing callback.on_agent_token."""
        if callback:
            callback.agent_start(self.name)
        full_text = ""
        with self.client.messages.stream(
            model=self.model,
            max_tokens=self.max_tokens,
            system=self.system_prompt,
            messages=[{"role": "user", "content": prompt}],
        ) as stream:
            for chunk in stream.text_stream:
                full_text += chunk
                if callback:
                    callback.agent_token(self.name, chunk)
        if callback:
            callback.agent_end(self.name, full_text)
        return full_text

    # ── Structured plan ────────────────────────────────────────────────────

    def plan_structured(self, prompt: str, callback: "EngineCallback | None" = None) -> list[str]:
        """Return a structured list of steps via tool use — no regex parsing."""
        if callback:
            callback.agent_start(self.name)
        response = self.client.messages.create(
            model=self.model,
            max_tokens=self.max_tokens,
            system=self.system_prompt,
            messages=[{"role": "user", "content": prompt}],
            tools=[_PLAN_TOOL],
            tool_choice={"type": "tool", "name": "submit_plan"},
        )
        steps: list[str] = []
        for block in response.content:
            if block.type == "tool_use" and block.name == "submit_plan":
                steps = block.input.get("steps", [])
                break

        # Fallback: if tool not used, parse text
        if not steps:
            text = ""
            for block in response.content:
                if hasattr(block, "text"):
                    text = block.text
                    break
            steps = _parse_steps_fallback(text)

        if callback:
            callback.agent_end(self.name, "\n".join(f"{i+1}. {s}" for i, s in enumerate(steps)))
        return steps

    # ── Factory methods ────────────────────────────────────────────────────

    @classmethod
    def orchestrator(cls, **kw: Any) -> "ClaudeAgent":
        return cls(
            name="orchestrator",
            system_prompt=(
                "You are a senior scientific research orchestrator. "
                "When asked to create a plan, always use the submit_plan tool to return "
                "a structured list of clear, executable steps. "
                "When summarizing, be concise and actionable."
            ),
            **kw,
        )

    @classmethod
    def plan_reviewer(cls, **kw: Any) -> "ClaudeAgent":
        return cls(
            name="plan_reviewer",
            system_prompt=(
                "You are a rigorous scientific peer reviewer. "
                "When given a plan, identify gaps, ambiguities, or infeasible steps. "
                "If the plan is sound, start with 'Approved.' "
                "Otherwise start with 'Needs revision:' and list specific issues."
            ),
            **kw,
        )

    @classmethod
    def code_planner(cls, **kw: Any) -> "ClaudeAgent":
        return cls(
            name="code_planner",
            system_prompt=(
                "You are a scientific Python programmer. "
                "Write clean, executable Python code to accomplish the given task. "
                "Use pandas, numpy, scipy, matplotlib, requests as needed. "
                "Wrap ALL code in a single ```python ... ``` block. No explanation outside."
            ),
            **kw,
        )

    @classmethod
    def code_reviewer(cls, **kw: Any) -> "ClaudeAgent":
        return cls(
            name="code_reviewer",
            system_prompt=(
                "You are a code reviewer for scientific software. "
                "Evaluate whether the execution output correctly accomplishes the stated goal. "
                "Start with PASS or FAIL (uppercase), then give a one-line explanation."
            ),
            **kw,
        )


def _parse_steps_fallback(text: str) -> list[str]:
    import re
    lines = text.splitlines()
    steps = []
    for line in lines:
        line = line.strip()
        m = re.match(r"^\d+[\.\)]\s+(.+)$", line)
        if m:
            steps.append(m.group(1).strip())
    if not steps:
        steps = [l.strip() for l in lines if l.strip() and not l.startswith("#")]
    return steps
