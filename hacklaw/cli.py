"""
hackaton-claw CLI

Modes:
    hacklaw "goal"                    — dual-loop analysis
    hacklaw cua "do this on my PC"    — BashCUA (headless)
    hacklaw browse "find X on web"    — BrowserCUA (Playwright)
    hacklaw notion search "query"     — search Notion pages
    hacklaw notion append <id> "text" — append to Notion page
"""

from __future__ import annotations

import argparse
import logging
import os
import sys

from hacklaw.agents.claude_agent import ClaudeAgent
from hacklaw.agents.executor import DirectExecutor
from hacklaw.core.loop import DualLoopEngine, LoopConfig
from hacklaw.core.workspace import Workspace


# --------------------------------------------------------------------------- #
# Engine builder                                                               #
# --------------------------------------------------------------------------- #

def build_engine(ws: Workspace, model: str, strategic_rounds: int, max_steps: int) -> DualLoopEngine:
    cfg = LoopConfig(strategic_rounds=strategic_rounds, max_steps=max_steps)
    return DualLoopEngine(
        orchestrator=ClaudeAgent.orchestrator(model=model),
        plan_reviewer=ClaudeAgent.plan_reviewer(model=model),
        code_planner=ClaudeAgent.code_planner(model=model),
        executor=DirectExecutor(workspace=ws),
        code_reviewer=ClaudeAgent.code_reviewer(model=model),
        workspace=ws,
        config=cfg,
    )


# --------------------------------------------------------------------------- #
# Sub-commands                                                                 #
# --------------------------------------------------------------------------- #

def cmd_analyze(args: argparse.Namespace) -> int:
    ws = Workspace(args.workspace)
    print(f"\nWorkspace: {ws.run_dir}\n")
    engine = build_engine(ws, args.model, args.rounds, args.steps)

    print("[ Strategic Loop ] Generating plan...\n")
    result = engine.run(args.goal)

    _print_section("PLAN")
    for i, step in enumerate(result.plan, 1):
        print(f"  {i}. {step}")

    _print_section("EXECUTION")
    for s in result.steps:
        status = "OK" if s.passed else "FAIL"
        print(f"  [{status}] Step {s.step_id + 1}: {s.description[:70]}")

    _print_section("SUMMARY")
    print(result.summary)

    # Optional: push to Notion
    if args.notion_page:
        _push_to_notion(args.notion_page, f"Run: {args.goal[:60]}", result.summary)

    print(f"\nTrace:   {ws.log_path}")
    print(f"Summary: {ws.summary_path()}")
    return 0 if result.success else 1


def cmd_cua(args: argparse.Namespace) -> int:
    from hacklaw.agents.cua import BashCUA
    ws = Workspace(args.workspace)
    agent = BashCUA(workspace_dir=ws.run_dir)
    print(f"\n[BashCUA] Goal: {args.goal}\n")
    result = agent.run(args.goal)
    print(result)
    ws.save("cua_result", result, ".md")
    if args.notion_page:
        _push_to_notion(args.notion_page, f"CUA: {args.goal[:60]}", result)
    return 0


def cmd_browse(args: argparse.Namespace) -> int:
    from hacklaw.agents.cua import BrowserCUA
    ws = Workspace(args.workspace)
    agent = BrowserCUA(workspace_dir=ws.run_dir, headless=not args.show)
    print(f"\n[BrowserCUA] Goal: {args.goal}\n")
    result = agent.run(args.goal, start_url=args.url)
    print(result)
    ws.save("browse_result", result, ".md")
    if args.notion_page:
        _push_to_notion(args.notion_page, f"Browse: {args.goal[:60]}", result)
    return 0


def cmd_notion(args: argparse.Namespace) -> int:
    from hacklaw.skills.notion import NotionClient, search_pages, get_page_content
    notion = NotionClient()

    if args.notion_cmd == "search":
        pages = search_pages(args.query)
        if not pages:
            print("No pages found.")
        for p in pages:
            print(str(p))

    elif args.notion_cmd == "read":
        content = get_page_content(args.page_id)
        print(content)

    elif args.notion_cmd == "append":
        notion.append_result(args.page_id, args.content)
        print("Done.")

    elif args.notion_cmd == "save-run":
        ws = Workspace(args.workspace)
        content = args.content or ws.summary_path().read_text() if ws.summary_path().exists() else ""
        page = notion.save_run(args.page_id, args.title, content)
        print(f"Created: {page.url}")

    return 0


# --------------------------------------------------------------------------- #
# Helpers                                                                      #
# --------------------------------------------------------------------------- #

def _print_section(title: str) -> None:
    print("\n" + "=" * 60)
    print(title)
    print("=" * 60)


def _push_to_notion(page_ref: str, title: str, content: str) -> None:
    try:
        from hacklaw.skills.notion import NotionClient
        notion = NotionClient()
        notion.save_run(page_ref, title, content)
        print(f"[notion] Saved to {page_ref!r}")
    except Exception as e:
        print(f"[notion] Could not save: {e}")


# --------------------------------------------------------------------------- #
# Main                                                                         #
# --------------------------------------------------------------------------- #

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="hacklaw",
        description="hackaton-claw — multi-agent scientific analysis",
    )
    parser.add_argument("--workspace", default="workspace")
    parser.add_argument("--model", default="claude-sonnet-4-6")
    parser.add_argument("--notion-page", default=None, metavar="PAGE_ID_OR_TITLE",
                        help="Push results to this Notion page")
    parser.add_argument("-v", "--verbose", action="store_true")

    sub = parser.add_subparsers(dest="cmd")

    # analyze (default)
    p_analyze = sub.add_parser("analyze", help="Run dual-loop analysis (default)")
    p_analyze.add_argument("goal")
    p_analyze.add_argument("--rounds", type=int, default=2)
    p_analyze.add_argument("--steps", type=int, default=8)

    # cua
    p_cua = sub.add_parser("cua", help="BashCUA: run a task on your machine")
    p_cua.add_argument("goal")

    # browse
    p_browse = sub.add_parser("browse", help="BrowserCUA: navigate the web")
    p_browse.add_argument("goal")
    p_browse.add_argument("--url", default=None, help="Start URL")
    p_browse.add_argument("--show", action="store_true", help="Show browser window")

    # notion
    p_notion = sub.add_parser("notion", help="Interact with Notion")
    notion_sub = p_notion.add_subparsers(dest="notion_cmd")

    ns = notion_sub.add_parser("search")
    ns.add_argument("query")

    nr = notion_sub.add_parser("read")
    nr.add_argument("page_id")

    na = notion_sub.add_parser("append")
    na.add_argument("page_id")
    na.add_argument("content")

    nsr = notion_sub.add_parser("save-run")
    nsr.add_argument("page_id")
    nsr.add_argument("title")
    nsr.add_argument("content", nargs="?", default="")

    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
        datefmt="%H:%M:%S",
    )

    if not os.environ.get("ANTHROPIC_API_KEY"):
        print("ERROR: ANTHROPIC_API_KEY not set.", file=sys.stderr)
        return 1

    # Default: if first arg doesn't match a subcommand, treat as analyze goal
    if args.cmd is None:
        remaining = argv or sys.argv[1:]
        non_flags = [a for a in remaining if not a.startswith("-")]
        if non_flags:
            args.cmd = "analyze"
            args.goal = " ".join(non_flags)
            args.rounds = 2
            args.steps = 8
        else:
            parser.print_help()
            return 0

    dispatch = {
        "analyze": cmd_analyze,
        "cua": cmd_cua,
        "browse": cmd_browse,
        "notion": cmd_notion,
    }
    fn = dispatch.get(args.cmd)
    if fn:
        return fn(args)
    parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
