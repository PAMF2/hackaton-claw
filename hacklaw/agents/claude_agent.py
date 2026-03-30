"""
Claude-backed agent using the Anthropic SDK.
Each agent has a fixed system prompt defining its role.
"""

from __future__ import annotations

import os
from typing import Any

import anthropic

from hacklaw.agents.base import BaseAgent

_DEFAULT_MODEL = "claude-sonnet-4-6"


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

    def run(self, prompt: str, **kwargs: Any) -> str:
        response = self.client.messages.create(
            model=self.model,
            max_tokens=self.max_tokens,
            system=self.system_prompt,
            messages=[{"role": "user", "content": prompt}],
        )
        return response.content[0].text

    @classmethod
    def orchestrator(cls, **kw: Any) -> "ClaudeAgent":
        return cls(
            name="orchestrator",
            system_prompt=(
                "You are a senior scientific research orchestrator. "
                "Your job is to decompose complex research goals into clear, numbered, executable steps. "
                "Be precise, methodical, and always ground plans in what can actually be executed. "
                "Produce numbered lists (1. 2. 3. ...) — nothing else when creating a plan."
            ),
            **kw,
        )

    @classmethod
    def plan_reviewer(cls, **kw: Any) -> "ClaudeAgent":
        return cls(
            name="plan_reviewer",
            system_prompt=(
                "You are a rigorous scientific peer reviewer specializing in research methodology. "
                "When given a plan, identify gaps, ambiguities, or infeasible steps. "
                "If the plan is sound, start your response with 'Approved.' "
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
                "Given a task description, write clean, executable Python code to accomplish it. "
                "Use standard scientific libraries (pandas, numpy, scipy, matplotlib, requests). "
                "Wrap code in a single ```python ... ``` block. "
                "Include only the code block — no explanation before or after."
            ),
            **kw,
        )

    @classmethod
    def code_reviewer(cls, **kw: Any) -> "ClaudeAgent":
        return cls(
            name="code_reviewer",
            system_prompt=(
                "You are a code reviewer specializing in scientific software. "
                "Evaluate whether code output correctly accomplishes the stated goal. "
                "Start your response with PASS or FAIL (uppercase), then give a brief explanation."
            ),
            **kw,
        )
