"""
hackaton-claw — Streamlit UI
Run: streamlit run app.py
"""

from __future__ import annotations

import os
import queue
import sys
import threading
import time
from pathlib import Path

import streamlit as st

# ── Page config ────────────────────────────────────────────────────────────
st.set_page_config(
    page_title="hackaton-claw",
    page_icon="🦀",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ── Custom CSS ─────────────────────────────────────────────────────────────
st.markdown("""
<style>
    /* Dark science theme */
    .stApp { background-color: #0f1117; }

    .header-title {
        font-size: 2.4rem;
        font-weight: 800;
        background: linear-gradient(90deg, #4fc3f7, #7c4dff, #e040fb);
        -webkit-background-clip: text;
        -webkit-text-fill-color: transparent;
        margin-bottom: 0;
    }
    .header-sub {
        color: #607d8b;
        font-size: 0.95rem;
        margin-top: 0;
    }

    .card {
        background: #1a1d27;
        border: 1px solid #2a2d3e;
        border-radius: 12px;
        padding: 1.2rem 1.4rem;
        margin-bottom: 1rem;
    }
    .card-title {
        font-size: 0.75rem;
        text-transform: uppercase;
        letter-spacing: 0.1em;
        color: #607d8b;
        margin-bottom: 0.4rem;
    }
    .card-value {
        font-size: 1.5rem;
        font-weight: 700;
        color: #e0e0e0;
    }

    .step-ok   { color: #69f0ae; font-weight: 600; }
    .step-fail { color: #ff5252; font-weight: 600; }
    .step-pending { color: #ffd740; }

    .agent-badge {
        display: inline-block;
        font-size: 0.72rem;
        font-weight: 700;
        padding: 2px 8px;
        border-radius: 99px;
        margin-right: 6px;
        text-transform: uppercase;
        letter-spacing: 0.05em;
    }
    .badge-orchestrator { background: #1a237e; color: #82b1ff; }
    .badge-plan_reviewer { background: #1b5e20; color: #69f0ae; }
    .badge-code_planner { background: #4a148c; color: #ea80fc; }
    .badge-executor { background: #bf360c; color: #ffab40; }
    .badge-code_reviewer { background: #006064; color: #84ffff; }
    .badge-summary { background: #263238; color: #eceff1; }
    .badge-system { background: #37474f; color: #b0bec5; }

    /* Tab styling */
    .stTabs [data-baseweb="tab-list"] {
        gap: 4px;
        background: #1a1d27;
        border-radius: 8px;
        padding: 4px;
    }
    .stTabs [data-baseweb="tab"] {
        border-radius: 6px;
        color: #607d8b;
        padding: 6px 18px;
    }
    .stTabs [aria-selected="true"] {
        background: #2a2d3e !important;
        color: #e0e0e0 !important;
    }

    div[data-testid="stExpander"] {
        background: #1a1d27;
        border: 1px solid #2a2d3e;
        border-radius: 8px;
    }
    .stTextArea textarea {
        background: #1a1d27 !important;
        border: 1px solid #2a2d3e !important;
        color: #e0e0e0 !important;
        font-family: monospace;
    }
    .stButton button {
        border-radius: 8px;
        font-weight: 600;
    }
    .stTextInput input {
        background: #1a1d27 !important;
        border: 1px solid #2a2d3e !important;
        color: #e0e0e0 !important;
    }

    /* Remove default Streamlit padding on mobile */
    .block-container { padding-top: 1.5rem; padding-bottom: 2rem; }
</style>
""", unsafe_allow_html=True)


# ── Sidebar ────────────────────────────────────────────────────────────────
with st.sidebar:
    st.markdown("## ⚙️ Config")

    api_key = st.text_input(
        "Anthropic API Key",
        value=os.environ.get("ANTHROPIC_API_KEY", ""),
        type="password",
        key="api_key",
    )
    if api_key:
        os.environ["ANTHROPIC_API_KEY"] = api_key

    notion_token = st.text_input(
        "Notion Token",
        value=os.environ.get("NOTION_TOKEN", ""),
        type="password",
        key="notion_token",
    )
    if notion_token:
        os.environ["NOTION_TOKEN"] = notion_token

    notion_page = st.text_input(
        "Notion Page (ID ou título)",
        value=os.environ.get("NOTION_GROUP_PAGE", ""),
        placeholder="Grupo Faculdade",
        key="notion_page",
    )

    st.divider()
    model = st.selectbox(
        "Modelo",
        ["claude-sonnet-4-6", "claude-opus-4-6", "claude-haiku-4-5-20251001"],
        index=0,
    )
    rounds = st.slider("Planning rounds", 1, 4, 2)
    max_steps = st.slider("Max steps", 2, 12, 6)

    st.divider()
    st.caption("hackaton-claw v0.1")
    st.caption("[GitHub](https://github.com/PAMF2/hackaton-claw)")


# ── Header ─────────────────────────────────────────────────────────────────
st.markdown('<p class="header-title">🦀 hackaton-claw</p>', unsafe_allow_html=True)
st.markdown(
    '<p class="header-sub">multi-agent autonomous scientific analysis • '
    'K-Dense dual-loop • CUA • Notion</p>',
    unsafe_allow_html=True,
)
st.divider()


# ── Tabs ───────────────────────────────────────────────────────────────────
tab_analyze, tab_cua, tab_browse, tab_notion, tab_trace = st.tabs([
    "🔬 Analyze", "🤖 CUA", "🌐 Browse", "📓 Notion", "📋 Trace"
])


# ============================================================ ANALYZE TAB ==
with tab_analyze:
    st.markdown("### Research Goal")
    goal = st.text_area(
        "",
        placeholder="Ex: Analyze OCT biomarkers predictive of diabetic macular edema progression...",
        height=100,
        key="analyze_goal",
        label_visibility="collapsed",
    )

    push_notion = st.checkbox("Salvar resultado no Notion", value=bool(notion_page))

    col_run, _ = st.columns([1, 4])
    with col_run:
        run_btn = st.button("▶ Rodar Análise", type="primary", use_container_width=True)

    if run_btn:
        if not api_key:
            st.error("Configure o Anthropic API Key na sidebar.")
        elif not goal.strip():
            st.warning("Digite um goal.")
        else:
            _run_analysis(goal, model, rounds, max_steps, notion_page if push_notion else None)


def _run_analysis(goal, model, rounds, max_steps, notion_page_ref):
    from hacklaw.agents.claude_agent import ClaudeAgent
    from hacklaw.agents.executor import DirectExecutor
    from hacklaw.core.loop import DualLoopEngine, LoopConfig
    from hacklaw.core.workspace import Workspace

    ws = Workspace("workspace")
    cfg = LoopConfig(strategic_rounds=rounds, max_steps=max_steps)
    engine = DualLoopEngine(
        orchestrator=ClaudeAgent.orchestrator(model=model),
        plan_reviewer=ClaudeAgent.plan_reviewer(model=model),
        code_planner=ClaudeAgent.code_planner(model=model),
        executor=DirectExecutor(workspace=ws),
        code_reviewer=ClaudeAgent.code_reviewer(model=model),
        workspace=ws,
        config=cfg,
    )

    status_box = st.empty()
    plan_box = st.empty()
    steps_box = st.empty()
    summary_box = st.empty()

    status_box.info("🧠 Strategic Loop: gerando plano...")

    with st.spinner("Processando..."):
        result = engine.run(goal)

    status_box.success(f"✅ Concluído — {sum(s.passed for s in result.steps)}/{len(result.steps)} steps OK")

    # Plan
    with plan_box.container():
        st.markdown("**Plano gerado**")
        for i, step in enumerate(result.plan, 1):
            st.markdown(f"`{i}.` {step}")

    # Steps
    with steps_box.container():
        st.markdown("**Execução**")
        cols = st.columns(min(len(result.steps), 4))
        for i, (step, col) in enumerate(zip(result.steps, cols * 10)):
            with col:
                status = "✅" if step.passed else "❌"
                st.markdown(
                    f'<div class="card">'
                    f'<div class="card-title">Step {step.step_id + 1}</div>'
                    f'<div class="card-value">{status}</div>'
                    f'<div style="color:#607d8b;font-size:0.8rem;margin-top:4px">{step.description[:50]}...</div>'
                    f'</div>',
                    unsafe_allow_html=True,
                )

    # Summary
    with summary_box.container():
        st.markdown("---")
        st.markdown("### 📝 Summary")
        st.markdown(result.summary)

        st.download_button(
            "⬇ Download summary.md",
            data=result.summary,
            file_name="summary.md",
            mime="text/markdown",
        )

    # Notion push
    if notion_page_ref:
        try:
            from hacklaw.skills.notion import NotionClient
            n = NotionClient()
            page = n.save_run(notion_page_ref, f"hacklaw: {goal[:60]}", result.summary)
            st.success(f"📓 Salvo no Notion: {page.url}")
        except Exception as e:
            st.warning(f"Notion: {e}")

    # Store trace path in session
    st.session_state["last_trace"] = str(ws.log_path)
    st.session_state["last_workspace"] = str(ws.run_dir)

    # Show figures if any
    fig_dir = ws.run_dir / "figures"
    if fig_dir.exists():
        figs = list(fig_dir.glob("*.png"))
        if figs:
            st.markdown("**Figuras geradas**")
            fig_cols = st.columns(min(len(figs), 3))
            for fig, col in zip(figs, fig_cols):
                with col:
                    st.image(str(fig), caption=fig.name)


# ================================================================ CUA TAB ==
with tab_cua:
    st.markdown("### BashCUA — Agente no seu computador")
    st.caption("Usa bash + file tools para executar tarefas diretamente na máquina.")

    cua_goal = st.text_area(
        "",
        placeholder=(
            "Ex: Busca os 5 artigos mais citados sobre transformers em visão no arXiv e salva em workspace/artigos.md"
        ),
        height=100,
        key="cua_goal",
        label_visibility="collapsed",
    )

    cua_notion = st.checkbox("Salvar resultado no Notion ", value=False, key="cua_notion")
    col_cua, _ = st.columns([1, 4])
    with col_cua:
        cua_btn = st.button("▶ Rodar CUA", type="primary", use_container_width=True)

    if cua_btn:
        if not api_key:
            st.error("Configure o Anthropic API Key na sidebar.")
        elif not cua_goal.strip():
            st.warning("Digite um goal.")
        else:
            _run_cua(cua_goal, notion_page if cua_notion else None)


def _run_cua(goal, notion_page_ref):
    from hacklaw.agents.cua import BashCUA
    from hacklaw.core.workspace import Workspace

    ws = Workspace("workspace")
    agent = BashCUA(workspace_dir=ws.run_dir)

    with st.spinner("CUA em execução..."):
        result = agent.run(goal)

    st.markdown("**Resultado**")
    st.code(result, language="markdown")
    ws.save("cua_result", result, ".md")

    st.download_button("⬇ Download", data=result, file_name="cua_result.md", mime="text/markdown")

    if notion_page_ref:
        try:
            from hacklaw.skills.notion import NotionClient
            n = NotionClient()
            page = n.save_run(notion_page_ref, f"CUA: {goal[:60]}", result)
            st.success(f"📓 Salvo no Notion: {page.url}")
        except Exception as e:
            st.warning(f"Notion: {e}")


# ============================================================== BROWSE TAB ==
with tab_browse:
    st.markdown("### BrowserCUA — Navegação web autônoma")
    st.caption("Playwright + Claude computer use para interagir com sites.")

    browse_goal = st.text_area(
        "",
        placeholder="Ex: Vai no Google Scholar, busca 'diabetic macular edema 2024' e retorna os títulos dos top 5 resultados",
        height=100,
        key="browse_goal",
        label_visibility="collapsed",
    )
    browse_url = st.text_input("URL inicial (opcional)", placeholder="https://scholar.google.com", key="browse_url")
    browse_notion = st.checkbox("Salvar resultado no Notion  ", value=False, key="browse_notion")

    col_b, _ = st.columns([1, 4])
    with col_b:
        browse_btn = st.button("▶ Navegar", type="primary", use_container_width=True)

    if browse_btn:
        if not api_key:
            st.error("Configure o Anthropic API Key na sidebar.")
        elif not browse_goal.strip():
            st.warning("Digite um goal.")
        else:
            _run_browse(browse_goal, browse_url or None, notion_page if browse_notion else None)


def _run_browse(goal, start_url, notion_page_ref):
    try:
        from hacklaw.agents.cua import BrowserCUA
    except ImportError:
        st.error("Instale Playwright: `pip install playwright && playwright install chromium`")
        return

    from hacklaw.core.workspace import Workspace
    ws = Workspace("workspace")
    agent = BrowserCUA(workspace_dir=ws.run_dir, headless=True)

    with st.spinner("Navegando..."):
        result = agent.run(goal, start_url=start_url)

    st.markdown("**Resultado**")
    st.markdown(result)
    ws.save("browse_result", result, ".md")

    if notion_page_ref:
        try:
            from hacklaw.skills.notion import NotionClient
            n = NotionClient()
            page = n.save_run(notion_page_ref, f"Browse: {goal[:60]}", result)
            st.success(f"📓 Salvo no Notion: {page.url}")
        except Exception as e:
            st.warning(f"Notion: {e}")


# ============================================================== NOTION TAB ==
with tab_notion:
    st.markdown("### Notion")

    n_action = st.radio("Ação", ["Buscar páginas", "Ler página", "Adicionar conteúdo"], horizontal=True)

    if n_action == "Buscar páginas":
        n_query = st.text_input("Busca", placeholder="Grupo Faculdade")
        if st.button("🔍 Buscar") and n_query:
            _notion_search(n_query)

    elif n_action == "Ler página":
        n_page_id = st.text_input("ID ou título da página")
        if st.button("📖 Ler") and n_page_id:
            _notion_read(n_page_id)

    elif n_action == "Adicionar conteúdo":
        n_page_id2 = st.text_input("ID ou título da página ", key="n_append_id")
        n_content = st.text_area("Conteúdo (markdown)", height=150, key="n_append_content")
        if st.button("➕ Adicionar") and n_page_id2 and n_content:
            _notion_append(n_page_id2, n_content)


def _notion_search(query):
    if not os.environ.get("NOTION_TOKEN"):
        st.error("Configure o NOTION_TOKEN na sidebar.")
        return
    try:
        from hacklaw.skills.notion import search_pages
        pages = search_pages(query)
        if not pages:
            st.info("Nenhuma página encontrada.")
        else:
            for p in pages:
                st.markdown(f"- **{p.title}** — `{p.id[:8]}...` | [abrir]({p.url})")
    except Exception as e:
        st.error(str(e))


def _notion_read(page_ref):
    if not os.environ.get("NOTION_TOKEN"):
        st.error("Configure o NOTION_TOKEN na sidebar.")
        return
    try:
        from hacklaw.skills.notion import NotionClient, get_page_content
        if len(page_ref.replace("-", "")) == 32:
            content = get_page_content(page_ref)
        else:
            n = NotionClient()
            page = n.find_page(page_ref)
            if not page:
                st.warning("Página não encontrada.")
                return
            content = get_page_content(page.id)
        st.markdown(content)
    except Exception as e:
        st.error(str(e))


def _notion_append(page_ref, content):
    if not os.environ.get("NOTION_TOKEN"):
        st.error("Configure o NOTION_TOKEN na sidebar.")
        return
    try:
        from hacklaw.skills.notion import NotionClient
        n = NotionClient()
        n.append_result(page_ref, content)
        st.success("Adicionado com sucesso!")
    except Exception as e:
        st.error(str(e))


# ============================================================== TRACE TAB ==
with tab_trace:
    st.markdown("### Trace do último run")

    trace_path = st.session_state.get("last_trace")
    ws_path = st.session_state.get("last_workspace")

    if not trace_path:
        # Try to find the most recent run
        workspace_dir = Path("workspace")
        runs = sorted(workspace_dir.glob("run_*"), reverse=True) if workspace_dir.exists() else []
        if runs:
            trace_path = str(runs[0] / "trace.jsonl")
            ws_path = str(runs[0])

    if trace_path and Path(trace_path).exists():
        import json

        st.caption(f"Workspace: `{ws_path}`")

        try:
            entries = [json.loads(l) for l in Path(trace_path).read_text().splitlines() if l.strip()]
        except Exception:
            entries = []

        if entries:
            # Stats row
            roles = [e.get("role", "?") for e in entries]
            unique_roles = list(dict.fromkeys(roles))
            cols = st.columns(len(unique_roles) + 1)
            with cols[0]:
                st.markdown(
                    f'<div class="card"><div class="card-title">Total events</div>'
                    f'<div class="card-value">{len(entries)}</div></div>',
                    unsafe_allow_html=True,
                )
            for i, role in enumerate(unique_roles, 1):
                cnt = roles.count(role)
                with cols[min(i, len(cols) - 1)]:
                    st.markdown(
                        f'<div class="card"><div class="card-title">{role}</div>'
                        f'<div class="card-value">{cnt}</div></div>',
                        unsafe_allow_html=True,
                    )

            st.divider()

            # Events
            for entry in entries:
                role = entry.get("role", "?")
                content = entry.get("content", "")
                step = entry.get("step", "")
                badge_class = f"badge-{role.replace(' ', '_')}"
                content_preview = str(content)[:800]

                with st.expander(
                    f"[{step}] {role.upper()}: {content_preview[:60]}...",
                    expanded=False,
                ):
                    st.markdown(
                        f'<span class="agent-badge {badge_class}">{role}</span>',
                        unsafe_allow_html=True,
                    )
                    st.code(content_preview, language="markdown")

        # Download trace
        trace_data = Path(trace_path).read_text()
        st.download_button("⬇ Download trace.jsonl", data=trace_data, file_name="trace.jsonl")

        # Show figures
        fig_dir = Path(ws_path) / "figures"
        if fig_dir.exists():
            figs = list(fig_dir.glob("*.png"))
            if figs:
                st.markdown("**Figuras**")
                fig_cols = st.columns(min(len(figs), 3))
                for fig, col in zip(figs, fig_cols):
                    with col:
                        st.image(str(fig), caption=fig.name, use_container_width=True)
    else:
        st.info("Rode uma análise primeiro para ver o trace aqui.")
