"""
hackaton-claw CLI

Usage:
    python -m hacklaw.cli "Analyze retinal OCT biomarkers for diabetic macular edema"
    python -m hacklaw.cli --help
"""

from __future__ import annotations

import argparse
import logging
import os
import sys

from hacklaw.agents.claude_agent import ClaudeAgent
from hacklaw.agents.executor import SandboxExecutor
from hacklaw.core.loop import DualLoopEngine, LoopConfig
from hacklaw.core.workspace import Workspace


def build_engine(ws: Workspace, model: str, strategic_rounds: int, max_steps: int) -> DualLoopEngine:
    cfg = LoopConfig(strategic_rounds=strategic_rounds, max_steps=max_steps)
    return DualLoopEngine(
        orchestrator=ClaudeAgent.orchestrator(model=model),
        plan_reviewer=ClaudeAgent.plan_reviewer(model=model),
        code_planner=ClaudeAgent.code_planner(model=model),
        executor=SandboxExecutor(),
        code_reviewer=ClaudeAgent.code_reviewer(model=model),
        workspace=ws,
        config=cfg,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="hacklaw",
        description="hackaton-claw: multi-agent scientific analysis",
    )
    parser.add_argument("goal", nargs="?", help="Research goal / question")
    parser.add_argument("--model", default="claude-sonnet-4-6", help="Claude model ID")
    parser.add_argument("--rounds", type=int, default=2, help="Strategic planning rounds")
    parser.add_argument("--steps", type=int, default=8, help="Max execution steps")
    parser.add_argument("--workspace", default="workspace", help="Workspace directory")
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
        datefmt="%H:%M:%S",
    )

    if not os.environ.get("ANTHROPIC_API_KEY"):
        print("ERROR: ANTHROPIC_API_KEY not set.", file=sys.stderr)
        return 1

    goal = args.goal
    if not goal:
        print("hackaton-claw — multi-agent scientific analysis\n")
        goal = input("Enter your research goal: ").strip()
        if not goal:
            print("No goal provided. Exiting.")
            return 1

    ws = Workspace(args.workspace)
    print(f"\nWorkspace: {ws.run_dir}\n")

    engine = build_engine(ws, args.model, args.rounds, args.steps)

    print("[ Strategic Loop ] Generating plan...\n")
    result = engine.run(goal)

    print("\n" + "=" * 60)
    print("PLAN")
    print("=" * 60)
    for i, step in enumerate(result.plan, 1):
        print(f"  {i}. {step}")

    print("\n" + "=" * 60)
    print("EXECUTION")
    print("=" * 60)
    for s in result.steps:
        status = "OK" if s.passed else "FAIL"
        print(f"  [{status}] Step {s.step_id + 1}: {s.description[:70]}")

    print("\n" + "=" * 60)
    print("SUMMARY")
    print("=" * 60)
    print(result.summary)

    print(f"\nFull trace: {ws.log_path}")
    print(f"Summary:    {ws.summary_path()}")

    return 0 if result.success else 1


if __name__ == "__main__":
    sys.exit(main())
