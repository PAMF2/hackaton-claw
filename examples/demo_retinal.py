"""
Demo: analyze retinal OCT biomarkers for diabetic macular edema.
Demonstrates hackaton-claw with a biomedical research goal.
"""

import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from hacklaw.agents.claude_agent import ClaudeAgent
from hacklaw.agents.executor import SandboxExecutor
from hacklaw.core.loop import DualLoopEngine, LoopConfig
from hacklaw.core.workspace import Workspace

GOAL = (
    "Perform a structured literature review and data analysis plan for: "
    "identifying OCT biomarkers predictive of diabetic macular edema progression. "
    "Include: key biomarkers found in recent literature, "
    "statistical methods used, and a Python stub for a simple classifier."
)


def main():
    ws = Workspace("workspace")
    cfg = LoopConfig(strategic_rounds=1, tactical_retries=2, max_steps=5)

    engine = DualLoopEngine(
        orchestrator=ClaudeAgent.orchestrator(),
        plan_reviewer=ClaudeAgent.plan_reviewer(),
        code_planner=ClaudeAgent.code_planner(),
        executor=SandboxExecutor(),
        code_reviewer=ClaudeAgent.code_reviewer(),
        workspace=ws,
        config=cfg,
    )

    result = engine.run(GOAL)

    print("\n=== SUMMARY ===")
    print(result.summary)
    print(f"\nTrace saved to: {ws.log_path}")


if __name__ == "__main__":
    main()
