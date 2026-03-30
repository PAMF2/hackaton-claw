"""
Dual-loop orchestration engine.

Strategic loop (high-level):
    Orchestrator → generates plan
    Plan Reviewer → validates / refines plan
    → iterates until plan is approved or max_rounds reached

Tactical loop (per-step execution):
    Code Planner → generates code/action for each step
    Code Executor → runs it in sandbox, captures output
    Code Reviewer → validates output, emits feedback
    → iterates until step passes or max_retries reached
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from hacklaw.agents.base import BaseAgent
    from hacklaw.core.workspace import Workspace

logger = logging.getLogger(__name__)


@dataclass
class LoopConfig:
    strategic_rounds: int = 2   # plan refinement rounds
    tactical_retries: int = 3   # retries per execution step
    max_steps: int = 10         # hard cap on plan steps


@dataclass
class StepResult:
    step_id: int
    description: str
    code: str
    output: str
    passed: bool
    feedback: str = ""


@dataclass
class RunResult:
    goal: str
    plan: list[str]
    steps: list[StepResult] = field(default_factory=list)
    summary: str = ""
    success: bool = False


class DualLoopEngine:
    def __init__(
        self,
        orchestrator: "BaseAgent",
        plan_reviewer: "BaseAgent",
        code_planner: "BaseAgent",
        executor: "BaseAgent",
        code_reviewer: "BaseAgent",
        workspace: "Workspace",
        config: LoopConfig | None = None,
    ):
        self.orchestrator = orchestrator
        self.plan_reviewer = plan_reviewer
        self.code_planner = code_planner
        self.executor = executor
        self.code_reviewer = code_reviewer
        self.ws = workspace
        self.cfg = config or LoopConfig()

    # ------------------------------------------------------------------ #
    # Strategic loop                                                        #
    # ------------------------------------------------------------------ #

    def strategic_loop(self, goal: str) -> list[str]:
        self.ws.log("system", f"Goal: {goal}")
        plan_text = ""

        for round_i in range(self.cfg.strategic_rounds):
            logger.info(f"[strategic] round {round_i + 1}")

            if round_i == 0:
                plan_text = self.orchestrator.run(
                    f"Create a step-by-step analysis plan for the following goal.\n\nGoal: {goal}"
                )
            else:
                plan_text = self.orchestrator.run(
                    f"Revise the plan based on the reviewer's feedback.\n\n"
                    f"Original plan:\n{plan_text}\n\nFeedback:\n{feedback}"
                )

            self.ws.log("orchestrator", plan_text, {"round": round_i})

            feedback = self.plan_reviewer.run(
                f"Review this analysis plan. Point out any issues, gaps, or ambiguities.\n\n{plan_text}"
            )
            self.ws.log("plan_reviewer", feedback, {"round": round_i})

            if "approved" in feedback.lower() or "looks good" in feedback.lower():
                logger.info("[strategic] plan approved")
                break

        steps = self._parse_plan(plan_text)
        logger.info(f"[strategic] {len(steps)} steps")
        return steps[: self.cfg.max_steps]

    # ------------------------------------------------------------------ #
    # Tactical loop                                                         #
    # ------------------------------------------------------------------ #

    def tactical_loop(self, steps: list[str], context: str = "") -> list[StepResult]:
        results: list[StepResult] = []

        for i, step_desc in enumerate(steps):
            logger.info(f"[tactical] step {i + 1}/{len(steps)}: {step_desc[:60]}")
            result = self._execute_step(i, step_desc, context, results)
            results.append(result)
            context += f"\nStep {i + 1} output:\n{result.output}"

            if not result.passed:
                logger.warning(f"[tactical] step {i + 1} failed after retries")

        return results

    def _execute_step(
        self, step_id: int, description: str, context: str, prior: list[StepResult]
    ) -> StepResult:
        prior_summary = "\n".join(
            f"Step {r.step_id + 1}: {r.description}\nOutput: {r.output[:300]}" for r in prior[-3:]
        )
        code = ""
        output = ""
        feedback = ""

        for attempt in range(self.cfg.tactical_retries):
            # Code planner
            code_prompt = (
                f"Write Python code (or a tool call) to accomplish this step.\n\n"
                f"Step: {description}\n\n"
                f"Prior context:\n{prior_summary}\n\n"
                f"Global context:\n{context[:500]}"
            )
            if attempt > 0:
                code_prompt += f"\n\nPrevious attempt failed. Feedback:\n{feedback}"

            code = self.code_planner.run(code_prompt)
            self.ws.log("code_planner", code, {"step": step_id, "attempt": attempt})

            # Executor
            output = self.executor.run(code)
            self.ws.log("executor", output, {"step": step_id, "attempt": attempt})

            # Code reviewer
            review = self.code_reviewer.run(
                f"Review the following execution.\n\nCode:\n{code}\n\nOutput:\n{output}\n\n"
                f"Does it correctly accomplish: {description}?\n"
                f"Reply with PASS or FAIL, then explain."
            )
            self.ws.log("code_reviewer", review, {"step": step_id, "attempt": attempt})

            passed = review.strip().upper().startswith("PASS")
            feedback = review

            if passed:
                return StepResult(step_id, description, code, output, True, review)

        return StepResult(step_id, description, code, output, False, feedback)

    # ------------------------------------------------------------------ #
    # Full run                                                              #
    # ------------------------------------------------------------------ #

    def run(self, goal: str) -> RunResult:
        plan = self.strategic_loop(goal)
        steps = self.tactical_loop(plan)

        passed = sum(1 for s in steps if s.passed)
        summary_prompt = (
            f"Summarize the analysis results for the goal: {goal}\n\n"
            + "\n".join(
                f"Step {s.step_id + 1} ({'OK' if s.passed else 'FAIL'}): {s.description}\n{s.output[:400]}"
                for s in steps
            )
        )
        summary = self.orchestrator.run(summary_prompt)
        self.ws.log("summary", summary)
        self.ws.summary_path().write_text(summary)

        return RunResult(
            goal=goal,
            plan=plan,
            steps=steps,
            summary=summary,
            success=passed == len(steps),
        )

    # ------------------------------------------------------------------ #
    # Helpers                                                               #
    # ------------------------------------------------------------------ #

    @staticmethod
    def _parse_plan(text: str) -> list[str]:
        """Extract numbered steps from plan text."""
        import re
        lines = text.splitlines()
        steps = []
        for line in lines:
            line = line.strip()
            m = re.match(r"^\d+[\.\)]\s+(.+)$", line)
            if m:
                steps.append(m.group(1).strip())
        if not steps:
            # Fallback: treat non-empty lines as steps
            steps = [l.strip() for l in lines if l.strip() and not l.startswith("#")]
        return steps
