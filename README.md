# hackaton-claw

Multi-agent autonomous scientific analysis system.

Inspired by:
- [SciClaw](https://sciclaw.ai) — paired-scientist AI model
- [K-Dense Analyst](https://arxiv.org/abs/2508.07043) — dual-loop multi-agent architecture
- [Agentic AI and the Next Intelligence Explosion](https://arxiv.org/abs/2603.20639)

Built on Claude (Anthropic API).

---

## Architecture

```
Goal
 │
 ▼
┌─────────────────────────────────────────┐
│           STRATEGIC LOOP                │
│  Orchestrator ←──────→ Plan Reviewer    │
│  (generates plan)     (validates plan)  │
└───────────────┬─────────────────────────┘
                │ approved plan (N steps)
                ▼
┌─────────────────────────────────────────┐
│           TACTICAL LOOP (per step)      │
│  Code Planner → Executor → Reviewer     │
│  (generates code) (runs it) (PASS/FAIL) │
│       ↑__________retry if FAIL__________│
└─────────────────────────────────────────┘
                │
                ▼
          Summary + Evidence Trail
          (workspace/run_<ts>/)
```

All agents are backed by Claude. The executor runs Python in a local sandbox.

---

## Quick Start

```bash
# Install
pip install -e ".[dev]"

# Set API key
cp .env.example .env
# edit .env with your ANTHROPIC_API_KEY

# Run
export $(cat .env | xargs)
hacklaw "Analyze key biomarkers for diabetic retinopathy progression"

# Or interactively
hacklaw
```

---

## CLI Options

```
hacklaw [goal] [--model MODEL] [--rounds N] [--steps N] [--workspace DIR] [-v]

  goal        Research goal / question (prompted if omitted)
  --model     Claude model ID (default: claude-sonnet-4-6)
  --rounds    Strategic planning rounds (default: 2)
  --steps     Max execution steps (default: 8)
  --workspace Output directory (default: workspace/)
  -v          Verbose logging
```

---

## Examples

```bash
# Biomedical literature analysis
hacklaw "Summarize current evidence for anti-VEGF treatment in DME"

# Data analysis stub
hacklaw "Write a Python pipeline for preprocessing retinal OCT images with contrast enhancement"

# Run examples directly
python examples/demo_retinal.py
python examples/demo_literature.py
```

---

## Skills

| Skill | Description |
|-------|-------------|
| `literature.search()` | Search PubMed + arXiv, returns markdown |
| `SandboxExecutor` | Executes Python code safely, captures stdout |

---

## Workspace

Each run creates `workspace/run_<timestamp>/`:
- `trace.jsonl` — full agent-by-agent log
- `summary.md` — final synthesis

---

## Project Structure

```
hacklaw/
├── agents/
│   ├── base.py          # BaseAgent ABC
│   ├── claude_agent.py  # Claude-backed agents (4 roles)
│   └── executor.py      # Sandboxed Python executor
├── core/
│   ├── loop.py          # DualLoopEngine
│   └── workspace.py     # Evidence trail
└── skills/
    └── literature.py    # PubMed + arXiv search
examples/
├── demo_retinal.py
└── demo_literature.py
workspace/               # Run outputs (gitignored)
```
