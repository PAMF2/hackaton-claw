"""
hackaton-claw — Streamlit UI
Run: streamlit run app.py
"""
from __future__ import annotations

import io
import json
import os
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any

import streamlit as st

# ── Page config ─────────────────────────────────────────────────────────────
st.set_page_config(
    page_title="hackaton-claw",
    page_icon="🦀",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ── CSS ──────────────────────────────────────────────────────────────────────
st.markdown("""
<style>
.stApp { background: #0d1117; }
.header-title {
    font-size: 2.2rem; font-weight: 800;
    background: linear-gradient(90deg,#58a6ff,#bc8cff,#f778ba);
    -webkit-background-clip: text; -webkit-text-fill-color: transparent;
}
.header-sub { color: #8b949e; font-size: .9rem; margin-top: -8px; }
.card {
    background: #161b22; border: 1px solid #30363d;
    border-radius: 10px; padding: 1rem 1.2rem; margin-bottom: .8rem;
}
.card-label { font-size: .7rem; text-transform: uppercase;
    letter-spacing: .1em; color: #8b949e; }
.card-value { font-size: 1.4rem; font-weight: 700; color: #c9d1d9; }
.step-ok   { color: #3fb950; }
.step-fail { color: #f85149; }
.step-skip { color: #d29922; }
.agent-pill {
    display: inline-block; font-size: .65rem; font-weight: 700;
    padding: 2px 8px; border-radius: 20px; margin-right: 4px;
    text-transform: uppercase; letter-spacing: .06em;
}
.pill-orchestrator  { background:#1d2d5e; color:#79c0ff; }
.pill-plan_reviewer { background:#1a3524; color:#56d364; }
.pill-code_planner  { background:#3d1f6b; color:#d2a8ff; }
.pill-executor      { background:#4a1e10; color:#ffa657; }
.pill-code_reviewer { background:#0e4044; color:#39d353; }
.pill-summary       { background:#21262d; color:#8b949e; }
.stream-box {
    background: #161b22; border: 1px solid #30363d; border-radius: 8px;
    padding: .8rem 1rem; font-family: monospace; font-size: .8rem;
    color: #c9d1d9; min-height: 60px; white-space: pre-wrap;
    word-break: break-word; max-height: 240px; overflow-y: auto;
}
.run-item {
    background: #161b22; border: 1px solid #30363d; border-radius: 8px;
    padding: .6rem .8rem; margin-bottom: .4rem; cursor: pointer;
    font-size: .82rem;
}
.run-item:hover { border-color: #58a6ff; }
div[data-testid="stExpander"] { background: #161b22; border: 1px solid #30363d; border-radius: 8px; }
.stTabs [data-baseweb="tab-list"] { background:#161b22; border-radius:8px; padding:4px; gap:4px; }
.stTabs [data-baseweb="tab"]      { border-radius:6px; color:#8b949e; }
.stTabs [aria-selected="true"]    { background:#21262d !important; color:#c9d1d9 !important; }
.stTextArea textarea, .stTextInput input, .stSelectbox div {
    background:#161b22 !important; border: 1px solid #30363d !important; color:#c9d1d9 !important;
}
.block-container { padding-top: 1.2rem; padding-bottom: 2rem; }
</style>
""", unsafe_allow_html=True)


# ── Session state defaults ───────────────────────────────────────────────────
def _init_state():
    defaults = {
        "stream_text": {},      # role → current streamed text
        "last_result": None,
        "last_trace": None,
        "last_workspace": None,
        "run_history": [],      # list of run_dir paths
        "plan_steps": [],
        "step_statuses": {},    # step_id → True/False/None
        "running": False,
    }
    for k, v in defaults.items():
        if k not in st.session_state:
            st.session_state[k] = v

_init_state()


# ── Sidebar ──────────────────────────────────────────────────────────────────
with st.sidebar:
    st.markdown("## ⚙️ Config")

    api_key = st.text_input("Anthropic API Key", value=os.environ.get("ANTHROPIC_API_KEY",""),
                             type="password")
    if api_key:
        os.environ["ANTHROPIC_API_KEY"] = api_key

    notion_token = st.text_input("Notion Token", value=os.environ.get("NOTION_TOKEN",""),
                                  type="password")
    if notion_token:
        os.environ["NOTION_TOKEN"] = notion_token

    notion_page = st.text_input("Notion Page (ID ou título)",
                                 value=os.environ.get("NOTION_GROUP_PAGE",""),
                                 placeholder="Grupo Faculdade")

    st.divider()
    model = st.selectbox("Modelo",
        ["claude-sonnet-4-6", "claude-opus-4-6", "claude-haiku-4-5-20251001"])
    rounds = st.slider("Planning rounds", 1, 3, 1)
    max_steps = st.slider("Max steps", 2, 10, 5)

    st.divider()
    st.markdown("### 📁 Histórico de runs")
    _ws = Path("workspace")
    _runs = sorted(_ws.glob("run_*"), reverse=True) if _ws.exists() else []
    if _runs:
        for run_dir in _runs[:8]:
            ts = run_dir.name.replace("run_", "")
            summary_file = run_dir / "summary.md"
            goal_preview = ""
            trace_file = run_dir / "trace.jsonl"
            if trace_file.exists():
                try:
                    first = json.loads(trace_file.read_text().splitlines()[0])
                    goal_preview = str(first.get("content",""))[:50]
                except Exception:
                    pass
            if st.button(f"🗂 {ts[:13]}", key=f"hist_{run_dir.name}", use_container_width=True):
                st.session_state["last_trace"] = str(trace_file)
                st.session_state["last_workspace"] = str(run_dir)
                if summary_file.exists():
                    st.session_state["last_result"] = summary_file.read_text()
    else:
        st.caption("Nenhum run ainda.")

    st.divider()
    st.caption("hackaton-claw v0.2")
    st.caption("[PAMF2/hackaton-claw](https://github.com/PAMF2/hackaton-claw)")


# ── Header ───────────────────────────────────────────────────────────────────
st.markdown('<p class="header-title">🦀 hackaton-claw</p>', unsafe_allow_html=True)
st.markdown('<p class="header-sub">multi-agent scientific analysis · dual-loop · CUA · Notion</p>',
            unsafe_allow_html=True)
st.divider()


# ── Tabs ─────────────────────────────────────────────────────────────────────
tab_analyze, tab_cua, tab_browse, tab_notion, tab_trace = st.tabs([
    "🔬 Analyze", "🤖 CUA", "🌐 Browse", "📓 Notion", "📋 Trace",
])


# ═══════════════════════════════════════════════════════ ANALYZE ════════════
with tab_analyze:
    col_left, col_right = st.columns([3, 2])

    with col_left:
        st.markdown("#### Goal")
        goal_input = st.text_area("", height=90,
            placeholder="Ex: Analyze OCT biomarkers for diabetic macular edema progression...",
            key="analyze_goal", label_visibility="collapsed")

        # File upload
        uploaded = st.file_uploader(
            "Attach file (PDF, CSV, TXT, MD)",
            type=["pdf", "csv", "txt", "md"],
            key="analyze_file",
        )

        push_notion_chk = st.checkbox("Salvar no Notion", value=bool(notion_page))
        use_memory_chk = st.checkbox("Usar memória de runs anteriores", value=True)

        if st.button("▶ Rodar Análise", type="primary", use_container_width=False,
                     disabled=st.session_state["running"]):
            if not api_key:
                st.error("Configure o Anthropic API Key na sidebar.")
            elif not goal_input.strip():
                st.warning("Digite um goal.")
            else:
                _run_analysis_ui(
                    goal_input, model, rounds, max_steps,
                    notion_page if push_notion_chk else None,
                    use_memory_chk, uploaded,
                )

    with col_right:
        # Live plan display
        if st.session_state["plan_steps"]:
            st.markdown("**Plano**")
            for i, s in enumerate(st.session_state["plan_steps"], 1):
                status = st.session_state["step_statuses"].get(i-1)
                icon = "✅" if status is True else ("❌" if status is False else "⏳")
                st.markdown(f"`{i}.` {icon} {s}")

        # Summary
        if st.session_state["last_result"] and not st.session_state["running"]:
            st.divider()
            st.markdown("**Summary**")
            st.markdown(st.session_state["last_result"])
            st.download_button("⬇ summary.md",
                data=st.session_state["last_result"],
                file_name="summary.md", mime="text/markdown")


def _run_analysis_ui(goal, model, rounds, max_steps, notion_ref, use_memory, uploaded_file):
    from hacklaw.agents.claude_agent import ClaudeAgent
    from hacklaw.agents.executor import DirectExecutor
    from hacklaw.core.callback import EngineCallback
    from hacklaw.core.loop import DualLoopEngine, LoopConfig
    from hacklaw.core.memory import RunMemory
    from hacklaw.core.workspace import Workspace

    # Inject file content into goal
    if uploaded_file:
        file_context = _extract_file_content(uploaded_file)
        goal = f"{goal}\n\n---\nAttached file ({uploaded_file.name}):\n{file_context[:3000]}"

    ws = Workspace("workspace")
    mem = RunMemory("workspace") if use_memory else None

    # Reset state
    st.session_state["plan_steps"] = []
    st.session_state["step_statuses"] = {}
    st.session_state["running"] = True
    st.session_state["last_result"] = None
    st.session_state["stream_text"] = {}

    # Streamlit callback — updates session state directly (main thread)
    agent_box = st.empty()
    status_box = st.empty()

    def on_agent_start(role: str):
        st.session_state["stream_text"][role] = ""
        status_box.markdown(f'<span class="agent-pill pill-{role}">{role}</span> thinking…',
                            unsafe_allow_html=True)

    def on_agent_token(role: str, token: str):
        st.session_state["stream_text"][role] = (
            st.session_state["stream_text"].get(role, "") + token
        )
        text = st.session_state["stream_text"][role]
        # Show last 300 chars for brevity
        agent_box.markdown(
            f'<div class="stream-box">{text[-300:]}</div>',
            unsafe_allow_html=True,
        )

    def on_agent_end(role: str, text: str):
        agent_box.empty()

    def on_plan(steps: list[str]):
        st.session_state["plan_steps"] = steps

    def on_step_start(step_id: int, desc: str):
        st.session_state["step_statuses"][step_id] = None  # pending

    def on_step_end(step_id: int, passed: bool):
        st.session_state["step_statuses"][step_id] = passed

    cb = EngineCallback(
        on_agent_start=on_agent_start,
        on_agent_token=on_agent_token,
        on_agent_end=on_agent_end,
        on_plan=on_plan,
        on_step_start=on_step_start,
        on_step_end=on_step_end,
    )

    cfg = LoopConfig(strategic_rounds=rounds, max_steps=max_steps, parallel_steps=True)
    engine = DualLoopEngine(
        orchestrator=ClaudeAgent.orchestrator(model=model),
        plan_reviewer=ClaudeAgent.plan_reviewer(model=model),
        code_planner=ClaudeAgent.code_planner(model=model),
        executor=DirectExecutor(workspace=ws),
        code_reviewer=ClaudeAgent.code_reviewer(model=model),
        workspace=ws,
        config=cfg,
        memory=mem,
        callback=cb,
    )

    try:
        result = engine.run(goal)
    except Exception as e:
        st.error(f"Erro: {e}")
        st.session_state["running"] = False
        return

    st.session_state["last_result"] = result.summary
    st.session_state["last_trace"] = str(ws.log_path)
    st.session_state["last_workspace"] = str(ws.run_dir)
    st.session_state["running"] = False
    status_box.success(
        f"✅ Concluído — {sum(s.passed for s in result.steps)}/{len(result.steps)} steps OK"
    )

    # Notion push
    if notion_ref:
        try:
            from hacklaw.skills.notion import NotionClient
            page = NotionClient().save_run(notion_ref, f"hacklaw: {goal[:60]}", result.summary)
            st.success(f"📓 Notion: {page.url}")
        except Exception as e:
            st.warning(f"Notion: {e}")

    # Figures
    _show_figures(ws.run_dir)

    st.rerun()


# ═════════════════════════════════════════════════════════ CUA ══════════════
with tab_cua:
    st.markdown("#### BashCUA — agente no seu computador")
    st.caption("bash + file tools via Claude computer use")

    cua_goal = st.text_area("", height=90,
        placeholder="Ex: Busca os 5 artigos mais citados sobre transformers em visão médica no arXiv e salva em workspace/",
        key="cua_goal", label_visibility="collapsed")

    cua_notion = st.checkbox("Salvar no Notion ", key="cua_notion")
    if st.button("▶ Rodar CUA", type="primary"):
        if not api_key:
            st.error("Configure o API Key.")
        elif not cua_goal.strip():
            st.warning("Digite um goal.")
        else:
            _run_cua_ui(cua_goal, notion_page if cua_notion else None)


def _run_cua_ui(goal, notion_ref):
    from hacklaw.agents.cua import BashCUA
    from hacklaw.core.workspace import Workspace
    ws = Workspace("workspace")
    agent = BashCUA(workspace_dir=ws.run_dir)
    with st.spinner("CUA rodando..."):
        result = agent.run(goal)
    ws.save("cua_result", result, ".md")
    st.code(result, language="markdown")
    st.download_button("⬇ Download", data=result, file_name="cua_result.md", mime="text/markdown")
    if notion_ref:
        _push_notion(notion_ref, f"CUA: {goal[:60]}", result)


# ═══════════════════════════════════════════════════════ BROWSE ═════════════
with tab_browse:
    st.markdown("#### BrowserCUA — navegação web")
    st.caption("Playwright + Claude computer use (instale: `pip install '.[browser]' && playwright install chromium`)")

    b_goal = st.text_area("", height=90,
        placeholder="Ex: Vai no Google Scholar, busca 'diabetic macular edema 2024', retorna top 5 títulos",
        key="browse_goal", label_visibility="collapsed")
    b_url = st.text_input("URL inicial (opcional)", placeholder="https://scholar.google.com")
    b_show = st.checkbox("Mostrar janela do browser")
    b_notion = st.checkbox("Salvar no Notion  ", key="b_notion")

    if st.button("▶ Navegar", type="primary"):
        if not api_key:
            st.error("Configure o API Key.")
        elif not b_goal.strip():
            st.warning("Digite um goal.")
        else:
            _run_browse_ui(b_goal, b_url or None, not b_show, notion_page if b_notion else None)


def _run_browse_ui(goal, start_url, headless, notion_ref):
    try:
        from hacklaw.agents.cua import BrowserCUA
    except Exception:
        st.error("Instale Playwright: `pip install playwright && playwright install chromium`")
        return
    from hacklaw.core.workspace import Workspace
    ws = Workspace("workspace")
    agent = BrowserCUA(workspace_dir=ws.run_dir, headless=headless)
    with st.spinner("Navegando..."):
        result = agent.run(goal, start_url=start_url)
    ws.save("browse_result", result, ".md")
    st.markdown(result)
    if notion_ref:
        _push_notion(notion_ref, f"Browse: {goal[:60]}", result)


# ══════════════════════════════════════════════════════ NOTION ═══════════════
with tab_notion:
    st.markdown("#### Notion")
    n_action = st.radio("", ["Buscar páginas", "Ler página", "Adicionar conteúdo"],
                         horizontal=True, label_visibility="collapsed")

    if n_action == "Buscar páginas":
        q = st.text_input("Query", placeholder="Grupo Faculdade")
        if st.button("🔍 Buscar") and q:
            _notion_search_ui(q)

    elif n_action == "Ler página":
        pid = st.text_input("ID ou título")
        if st.button("📖 Ler") and pid:
            _notion_read_ui(pid)

    elif n_action == "Adicionar conteúdo":
        pid2 = st.text_input("ID ou título ", key="n_pid2")
        nc = st.text_area("Conteúdo (markdown)", height=120)
        if st.button("➕ Adicionar") and pid2 and nc:
            _notion_append_ui(pid2, nc)


def _notion_search_ui(query):
    if not os.environ.get("NOTION_TOKEN"):
        st.error("Configure o NOTION_TOKEN na sidebar.")
        return
    try:
        from hacklaw.skills.notion import search_pages
        pages = search_pages(query)
        if not pages:
            st.info("Nenhuma página encontrada.")
        for p in pages:
            st.markdown(f"- **{p.title}** `{p.id[:8]}` [abrir]({p.url})")
    except Exception as e:
        st.error(str(e))


def _notion_read_ui(page_ref):
    if not os.environ.get("NOTION_TOKEN"):
        st.error("Configure o NOTION_TOKEN.")
        return
    try:
        from hacklaw.skills.notion import NotionClient, get_page_content
        if len(page_ref.replace("-","")) == 32:
            content = get_page_content(page_ref)
        else:
            page = NotionClient().find_page(page_ref)
            content = get_page_content(page.id) if page else "Não encontrado."
        st.markdown(content)
    except Exception as e:
        st.error(str(e))


def _notion_append_ui(page_ref, content):
    if not os.environ.get("NOTION_TOKEN"):
        st.error("Configure o NOTION_TOKEN.")
        return
    try:
        from hacklaw.skills.notion import NotionClient
        NotionClient().append_result(page_ref, content)
        st.success("Adicionado!")
    except Exception as e:
        st.error(str(e))


# ════════════════════════════════════════════════════════ TRACE ══════════════
with tab_trace:
    trace_path = st.session_state.get("last_trace")
    ws_path = st.session_state.get("last_workspace")

    if not trace_path:
        _ws = Path("workspace")
        _runs = sorted(_ws.glob("run_*"), reverse=True) if _ws.exists() else []
        if _runs:
            trace_path = str(_runs[0] / "trace.jsonl")
            ws_path = str(_runs[0])

    if trace_path and Path(trace_path).exists():
        st.caption(f"Workspace: `{ws_path}`")

        try:
            entries = [json.loads(l) for l in Path(trace_path).read_text().splitlines() if l.strip()]
        except Exception:
            entries = []

        if entries:
            roles = [e.get("role","?") for e in entries]
            unique_roles = list(dict.fromkeys(roles))
            stat_cols = st.columns(min(len(unique_roles)+1, 6))
            with stat_cols[0]:
                st.markdown(f'<div class="card"><div class="card-label">Events</div>'
                            f'<div class="card-value">{len(entries)}</div></div>',
                            unsafe_allow_html=True)
            for i, role in enumerate(unique_roles[:5], 1):
                with stat_cols[i]:
                    st.markdown(f'<div class="card"><div class="card-label">{role}</div>'
                                f'<div class="card-value">{roles.count(role)}</div></div>',
                                unsafe_allow_html=True)

            st.divider()
            role_filter = st.multiselect("Filtrar por agente", unique_roles, default=unique_roles)
            for e in [x for x in entries if x.get("role") in role_filter]:
                role = e.get("role","?")
                content = str(e.get("content",""))
                with st.expander(f"[{e.get('step','')}] {role.upper()}: {content[:70]}…"):
                    st.markdown(f'<span class="agent-pill pill-{role}">{role}</span>',
                                unsafe_allow_html=True)
                    st.code(content[:1000], language="markdown")

        st.download_button("⬇ trace.jsonl",
            data=Path(trace_path).read_text(), file_name="trace.jsonl")

        _show_figures(Path(ws_path))
    else:
        st.info("Rode uma análise primeiro para ver o trace aqui.")


# ── Helpers ───────────────────────────────────────────────────────────────────

def _show_figures(run_dir: Path | str):
    fig_dir = Path(run_dir) / "figures"
    if not fig_dir.exists():
        return
    figs = list(fig_dir.glob("*.png"))
    if not figs:
        return
    st.markdown("**Figuras geradas**")
    cols = st.columns(min(len(figs), 3))
    for fig, col in zip(figs, cols):
        with col:
            st.image(str(fig), caption=fig.name, use_container_width=True)


def _push_notion(page_ref: str, title: str, content: str):
    if not os.environ.get("NOTION_TOKEN"):
        st.warning("NOTION_TOKEN não configurado.")
        return
    try:
        from hacklaw.skills.notion import NotionClient
        page = NotionClient().save_run(page_ref, title, content)
        st.success(f"📓 Notion: {page.url}")
    except Exception as e:
        st.warning(f"Notion: {e}")


def _extract_file_content(uploaded_file) -> str:
    """Extract text from PDF, CSV, TXT, or MD."""
    name = uploaded_file.name.lower()
    raw = uploaded_file.read()

    if name.endswith(".pdf"):
        try:
            from pypdf import PdfReader  # type: ignore
            reader = PdfReader(io.BytesIO(raw))
            return "\n".join(page.extract_text() or "" for page in reader.pages[:20])
        except ImportError:
            return "[PDF support: pip install pypdf]"
        except Exception as e:
            return f"[PDF error: {e}]"

    if name.endswith(".csv"):
        try:
            import pandas as pd
            df = pd.read_csv(io.BytesIO(raw))
            return f"Shape: {df.shape}\nColumns: {list(df.columns)}\n\n{df.head(20).to_string()}"
        except Exception as e:
            return f"[CSV error: {e}]"

    # TXT / MD
    try:
        return raw.decode("utf-8", errors="replace")
    except Exception:
        return "[Could not decode file]"
