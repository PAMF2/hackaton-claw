"""
Demo: hackaton-claw para grupo da faculdade.

Fluxo:
  1. BashCUA pesquisa artigos recentes no arXiv/PubMed
  2. Dual-loop faz análise estruturada
  3. Resultado é salvo em uma página Notion compartilhada do grupo

Configurar antes:
    ANTHROPIC_API_KEY=...
    NOTION_TOKEN=...        (integration token)
    NOTION_GROUP_PAGE=...   (ID ou título da página do grupo)
"""

import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from hacklaw.agents.claude_agent import ClaudeAgent
from hacklaw.agents.cua import BashCUA
from hacklaw.agents.executor import DirectExecutor
from hacklaw.core.loop import DualLoopEngine, LoopConfig
from hacklaw.core.workspace import Workspace

# ── Config ──────────────────────────────────────────────────────────────────
TOPIC = "transformer architectures for medical image segmentation 2024"
NOTION_PAGE = os.environ.get("NOTION_GROUP_PAGE", "")  # set in .env


def main():
    ws = Workspace("workspace")

    # Step 1: CUA faz uma busca rápida antes da análise
    print("[ CUA ] Buscando artigos recentes...")
    cua = BashCUA(workspace_dir=ws.run_dir)
    search_result = cua.run(
        f"Search arXiv for recent papers on: {TOPIC}. "
        "Use curl to query the arXiv API and return the top 5 titles with abstracts."
    )
    ws.save("cua_search", search_result, ".md")
    print(search_result[:500], "...\n")

    # Step 2: Análise estruturada com dual-loop
    print("[ Loop ] Iniciando análise...\n")
    cfg = LoopConfig(strategic_rounds=1, tactical_retries=2, max_steps=4)
    engine = DualLoopEngine(
        orchestrator=ClaudeAgent.orchestrator(),
        plan_reviewer=ClaudeAgent.plan_reviewer(),
        code_planner=ClaudeAgent.code_planner(),
        executor=DirectExecutor(workspace=ws),
        code_reviewer=ClaudeAgent.code_reviewer(),
        workspace=ws,
        config=cfg,
    )

    goal = (
        f"Analyze the following research results and produce a structured summary "
        f"suitable for a study group.\n\nSearch results:\n{search_result[:2000]}\n\n"
        f"Include: key trends, most impactful papers, open problems, and suggested next steps."
    )
    result = engine.run(goal)

    print("\n=== SUMMARY ===")
    print(result.summary)

    # Step 3: Push para Notion (se configurado)
    if NOTION_PAGE:
        from hacklaw.skills.notion import NotionClient
        notion = NotionClient()
        page = notion.save_run(
            NOTION_PAGE,
            f"hacklaw: {TOPIC[:50]}",
            result.summary,
        )
        print(f"\n[notion] Salvo em: {page.url}")
    else:
        print("\n[notion] NOTION_GROUP_PAGE não configurado — pulando sync.")

    print(f"\nTrace: {ws.log_path}")


if __name__ == "__main__":
    main()
