"""
Dual-loop orchestration engine — streaming, structured plan, replan, memory, parallel steps.

Strategic loop:
    Orchestrator.plan_structured() → JSON steps (no regex)
    Plan Reviewer → validates / refines
    → iterates until approved or max_rounds reached

Tactical loop (per step, parallel where independent):
    Code Planner → code
    Executor → runs it
    Code Reviewer → PASS / FAIL
    On failure: Orchestrator replans that step
"""
from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from hacklaw.agents.base import BaseAgent
    from hacklaw.agents.claude_agent import ClaudeAgent
    from hacklaw.core.callback import EngineCallback
    from hacklaw.core.memory import RunMemory
    from hacklaw.core.workspace import Workspace

logger = logging.getLogger(__name__)


@dataclass
class LoopConfig:
    strategic_rounds: int = 2
    tactical_retries: int = 3
    max_steps: int = 10
    parallel_steps: bool = True   # run independent steps in parallel


@dataclass
class StepResult:
    step_id: int
    description: str
    code: str
    output: str
    passed: bool
    feedback: str = ""
    replanned: bool = False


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
        orchestrator: "ClaudeAgent",
        plan_reviewer: "ClaudeAgent",
        code_planner: "ClaudeAgent",
        executor: "BaseAgent",
        code_reviewer: "ClaudeAgent",
        workspace: "Workspace",
        config: LoopConfig | None = None,
        memory: "RunMemory | None" = None,
        callback: "EngineCallback | None" = None,
    ):
        self.orchestrator = orchestrator
        self.plan_reviewer = plan_reviewer
        self.code_planner = code_planner
        self.executor = executor
        self.code_reviewer = code_reviewer
        self.ws = workspace
        self.cfg = config or LoopConfig()
        self.memory = memory
        self.cb = callback

    # ─────────────────────────────────────────── Strategic loop ──────────

    def strategic_loop(self, goal: str) -> list[str]:
        prior_context = ""
        if self.memory:
            prior = self.memory.load()
            if prior:
                prior_context = f"\n\nPrior research context (previous runs):\n{prior}"

        self.ws.log("system", f"Goal: {goal}")

        # Round 0: structured plan
        plan_prompt = (
            f"Create a step-by-step analysis plan for the following goal.{prior_context}\n\nGoal: {goal}"
        )
        steps = self.orchestrator.plan_structured(plan_prompt, self.cb)
        self.ws.log("orchestrator", "\n".join(f"{i+1}. {s}" for i, s in enumerate(steps)))

        if self.cb:
            self.cb.plan_ready(steps)

        # Refinement rounds
        for round_i in range(1, self.cfg.strategic_rounds):
            logger.info(f"[strategic] review round {round_i}")
            review_prompt = (
                f"Review this analysis plan. Identify gaps, ambiguities, or infeasible steps.\n\n"
                + "\n".join(f"{i+1}. {s}" for i, s in enumerate(steps))
            )
            feedback = self.plan_reviewer.stream(review_prompt, self.cb)
            self.ws.log("plan_reviewer", feedback, {"round": round_i})

            if feedback.strip().lower().startswith("approved"):
                logger.info("[strategic] plan approved early")
                break

            # Revise plan with feedback
            revise_prompt = (
                f"Revise the plan based on this feedback.\n\nFeedback: {feedback}"
                f"\n\nGoal: {goal}{prior_context}"
            )
            steps = self.orchestrator.plan_structured(revise_prompt, self.cb)
            self.ws.log("orchestrator", "\n".join(f"{i+1}. {s}" for i, s in enumerate(steps)),
                        {"round": round_i})
            if self.cb:
                self.cb.plan_ready(steps)

        logger.info(f"[strategic] {len(steps)} steps")
        return steps[: self.cfg.max_steps]

    # ─────────────────────────────────────────── Tactical loop ───────────

    def tactical_loop(self, steps: list[str], context: str = "") -> list[StepResult]:
        if self.cfg.parallel_steps and len(steps) > 1:
            return self._run_parallel(steps, context)
        return self._run_sequential(steps, context)

    def _run_sequential(self, steps: list[str], context: str) -> list[StepResult]:
        results: list[StepResult] = []
        for i, desc in enumerate(steps):
            if self.cb:
                self.cb.step_start(i, desc)
            result = self._execute_step(i, desc, context, results)
            results.append(result)
            context += f"\nStep {i+1} output:\n{result.output}"
            if self.cb:
                self.cb.step_end(i, result.passed)
        return results

    def _run_parallel(self, steps: list[str], initial_context: str) -> list[StepResult]:
        """Run independent steps in parallel; steps that reference prior outputs run sequentially."""
        results: list[StepResult | None] = [None] * len(steps)
        sequential_idx: list[int] = []
        parallel_idx: list[int] = []

        for i, desc in enumerate(steps):
            if i == 0 or _references_prior(desc, i):
                sequential_idx.append(i)
            else:
                parallel_idx.append(i)

        # Run independent steps in parallel
        if parallel_idx:
            with ThreadPoolExecutor(max_workers=min(4, len(parallel_idx))) as ex:
                futures = {
                    ex.submit(self._execute_step, i, steps[i], initial_context, []): i
                    for i in parallel_idx
                }
                for fut in as_completed(futures):
                    i = futures[fut]
                    if self.cb:
                        self.cb.step_start(i, steps[i])
                    result = fut.result()
                    results[i] = result
                    if self.cb:
                        self.cb.step_end(i, result.passed)

        # Run dependent steps sequentially with accumulated context
        context = initial_context
        for i in sequential_idx:
            if self.cb:
                self.cb.step_start(i, steps[i])
            prior = [r for r in results if r is not None]
            result = self._execute_step(i, steps[i], context, prior)
            results[i] = result
            context += f"\nStep {i+1} output:\n{result.output}"
            if self.cb:
                self.cb.step_end(i, result.passed)

        # Fill any None slots (shouldn't happen)
        for i, r in enumerate(results):
            if r is None:
                results[i] = StepResult(i, steps[i], "", "(skipped)", False)

        return results  # type: ignore[return-value]

    def _execute_step(
        self, step_id: int, description: str, context: str, prior: list[StepResult]
    ) -> StepResult:
        prior_summary = "\n".join(
            f"Step {r.step_id+1}: {r.description}\nOutput: {r.output[:300]}" for r in prior[-3:]
        )
        code = ""
        output = ""
        feedback = ""

        for attempt in range(self.cfg.tactical_retries):
            # Code planner
            code_prompt = (
                f"Write Python code to accomplish this step.\n\n"
                f"Step: {description}\n\nPrior context:\n{prior_summary}\n\nGlobal: {context[:400]}"
            )
            if attempt > 0:
                code_prompt += f"\n\nPrevious attempt failed:\n{feedback}\nFix the issue."

            code = self.code_planner.stream(code_prompt, self.cb)
            self.ws.log("code_planner", code, {"step": step_id, "attempt": attempt})

            output = self.executor.run(code)
            self.ws.log("executor", output, {"step": step_id, "attempt": attempt})

            review = self.code_reviewer.stream(
                f"Code:\n{code}\n\nOutput:\n{output}\n\n"
                f"Did it accomplish: {description}?\nReply PASS or FAIL then one line.",
                self.cb,
            )
            self.ws.log("code_reviewer", review, {"step": step_id, "attempt": attempt})
            feedback = review

            if review.strip().upper().startswith("PASS"):
                return StepResult(step_id, description, code, output, True, review)

        # All retries exhausted — try to replan this step
        return self._replan_step(step_id, description, code, output, feedback, context, prior)

    def _replan_step(
        self,
        step_id: int,
        description: str,
        last_code: str,
        last_output: str,
        feedback: str,
        context: str,
        prior: list[StepResult],
    ) -> StepResult:
        """Ask orchestrator to revise the failed step."""
        logger.warning(f"[replan] step {step_id+1} failed, asking orchestrator to revise")
        replan_prompt = (
            f"Step {step_id+1} failed after {self.cfg.tactical_retries} attempts.\n\n"
            f"Original step: {description}\n"
            f"Last error: {feedback}\n"
            f"Last output: {last_output[:500]}\n\n"
            f"Suggest a revised, simpler approach for this step, "
            f"or reply SKIP if this step cannot be accomplished."
        )
        revised = self.orchestrator.stream(replan_prompt, self.cb)
        self.ws.log("orchestrator", revised, {"step": step_id, "replan": True})

        if "SKIP" in revised.upper()[:20]:
            return StepResult(step_id, description, last_code, "(skipped by replan)", False, revised)

        if self.cb:
            self.cb.replan(step_id, revised[:80])

        # One more attempt with the revised approach
        code = self.code_planner.stream(
            f"Write Python code for this revised approach:\n{revised}\n\nContext: {context[:400]}",
            self.cb,
        )
        output = self.executor.run(code)
        review = self.code_reviewer.stream(
            f"Code:\n{code}\n\nOutput:\n{output}\n\nAccomplish: {revised[:200]}?\nPASS or FAIL.",
            self.cb,
        )
        passed = review.strip().upper().startswith("PASS")
        return StepResult(step_id, revised[:120], code, output, passed, review, replanned=True)

    # ─────────────────────────────────────────── Full run ─────────────────

    def run(self, goal: str) -> RunResult:
        plan = self.strategic_loop(goal)
        steps = self.tactical_loop(plan)

        summary_prompt = (
            f"Summarize the analysis for: {goal}\n\n"
            + "\n".join(
                f"Step {s.step_id+1} ({'OK' if s.passed else 'FAIL'}): {s.description}\n{s.output[:400]}"
                for s in steps
            )
        )
        summary = self.orchestrator.stream(summary_prompt, self.cb)
        self.ws.log("summary", summary)
        self.ws.summary_path().write_text(summary)

        # Persist to memory
        if self.memory:
            self.memory.append(goal, summary)

        return RunResult(
            goal=goal,
            plan=plan,
            steps=steps,
            summary=summary,
            success=all(s.passed for s in steps),
        )


def _references_prior(desc: str, step_idx: int) -> bool:
    """Heuristic: step likely depends on prior output."""
    import re
    desc_lower = desc.lower()
    if any(kw in desc_lower for kw in ("previous", "above", "prior", "result", "output", "from step")):
        return True
    if re.search(r"step\s+[1-9]", desc_lower):
        return True
    return False
