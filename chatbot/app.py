# --- diagnostics bootstrap: install crash/exception logging before app code ---
import os as _diag_os
import sys as _diag_sys

_diag_dir = _diag_os.path.dirname(_diag_os.path.abspath(__file__))
if _diag_dir not in _diag_sys.path:
    _diag_sys.path.insert(0, _diag_dir)
import app_diagnostics  # noqa: E402

app_diagnostics.install_diagnostics()
# --- end diagnostics bootstrap ---

import base64
import json
import pandas as pd
import streamlit as st
from logic import run_agentic_loop, stream_response, trim_context, _TRIM_THRESHOLD_CHARS

st.set_page_config(layout="wide", page_title="Chatbot demo")

col_title, col_help = st.columns([9, 1])
with col_title:
    st.header("Chatbot demo")
with col_help:
    with st.popover("ℹ️ Help"):
        st.markdown("""
**Databricks Assistant** — powered by Meta Llama 3.3 70B

Ask me anything about your Databricks environment:

**🗂 Catalog & Metadata**
- Describe catalogs, schemas, and tables
- Explain column types, constraints, and lineage
- Find objects by name or pattern

**⚙️ Clusters & Compute**
- List available SQL warehouses (ID, name, state, size, type)
- Describe cluster configurations and states
- Compare cluster policies and node types
- Advise on cluster sizing

**📋 Jobs & Workflows**
- Explain job definitions and schedules
- Describe task dependencies and run history
- Help diagnose job failures

**📓 Notebooks**
- Explain notebook code and logic
- Suggest improvements or rewrites

**📊 Visualizations** *(ask explicitly)*
- Plot data as bar, line, area, or scatter chart — describes schema, writes aggregation SQL, then plots
- Draw ER diagrams from table schemas (infers FK relationships)

**🔍 General**
- Write and explain SQL queries for Unity Catalog
- Reference objects using full qualified names (`catalog.schema.table`)
- Explain Databricks concepts and best practices
        """)

if "messages" not in st.session_state:
    st.session_state.messages = []
if "tool_cache" not in st.session_state:
    st.session_state.tool_cache = {}

# Incorporate ui_elements queued by the previous turn into the message history.
# This prevents double-rendering: elements are shown live during the turn, then
# stored for history replay only on the *next* rerun.
if "pending_ui_idx" in st.session_state:
    _idx = st.session_state["pending_ui_idx"]
    _pending = st.session_state["pending_ui_data"]
    del st.session_state["pending_ui_idx"]
    del st.session_state["pending_ui_data"]
    if 0 <= _idx < len(st.session_state.messages):
        st.session_state.messages[_idx]["_ui"] = _pending

# Reset per-rerun diagram dedup — session_state is re-read on every execution pass
st.session_state["_shown_diagrams"] = set()

_ctx_limit = _TRIM_THRESHOLD_CHARS // 4
with st.sidebar:
    st.caption("Context window")
    _ctx_indicator = st.empty()


def _update_ctx_indicator():
    tokens = sum(len(json.dumps(m)) for m in st.session_state.messages) // 4
    _ctx_indicator.progress(
        min(tokens / _ctx_limit, 1.0),
        text=f"{tokens:,} / {_ctx_limit:,} tokens",
    )


_CHART_FNS = {
    "bar": st.bar_chart,
    "line": st.line_chart,
    "area": st.area_chart,
    "scatter": st.scatter_chart,
}

_TOOL_LABELS: dict = {
    "list_warehouses": "Listing warehouses",
    "show_catalogs": "Listing catalogs",
    "show_schemas": "Listing schemas",
    "show_tables": "Listing tables",
    "describe_table": "Describing table",
    "select_data": "Fetching rows",
    "run_query": "Running SQL",
    "search_tables": "Searching tables",
    "display_table": "Preparing table",
    "plot_chart": "Building chart",
    "render_er_diagram": "Drawing ER diagram",
    "run_task": "Delegating task",
}


def _tool_label(name: str, args: dict) -> str:
    prefix = ""
    if name.startswith("↳ "):
        prefix, name = "↳ ", name[2:]
    base = _TOOL_LABELS.get(name, name)
    obj = args.get("table") or args.get("pattern") or args.get("schema") or args.get("catalog")
    if not obj and name == "run_task":
        task = args.get("task", "")
        obj = (task[:60] + "…") if len(task) > 60 else task
    return prefix + (f"{base}: {obj}" if obj else base)


def _render_ui_element(elem: dict):
    t = elem["type"]
    if t == "table":
        st.dataframe(elem["data"], use_container_width=True)
    elif t == "chart":
        if elem.get("title"):
            st.caption(elem["title"])
        df = pd.DataFrame(elem["data"])
        for col in elem.get("y_columns", []):
            if col in df.columns:
                df[col] = pd.to_numeric(df[col], errors="ignore")
        fn = _CHART_FNS.get(elem["chart_type"], st.bar_chart)
        fn(df, x=elem["x_column"], y=elem["y_columns"], use_container_width=True)
    elif t == "diagram":
        mermaid_code = elem["mermaid_code"]
        _shown = st.session_state.get("_shown_diagrams", set())
        if mermaid_code in _shown:
            return
        _shown.add(mermaid_code)
        st.session_state["_shown_diagrams"] = _shown
        if elem.get("title"):
            st.caption(elem["title"])
        b64 = base64.urlsafe_b64encode(mermaid_code.encode()).decode()
        ink_url = f"https://mermaid.ink/svg/{b64}"
        st.markdown(
            '<div style="width:100%;height:480px;background:#f0f4f8;border-radius:6px;">'
            f'<a href="{ink_url}" target="_blank"'
            ' title="Click to open full SVG in a new tab"'
            ' style="display:block;height:100%;">'
            f'<img src="{ink_url}"'
            ' style="width:100%;height:100%;object-fit:contain;cursor:zoom-in;">'
            "</a></div>",
            unsafe_allow_html=True,
        )
        with st.expander("Mermaid code — copy and paste into mermaid.live to edit"):
            st.code(mermaid_code, language=None)


_update_ctx_indicator()

for msg in st.session_state.messages:
    with st.chat_message(msg["role"]):
        st.write(msg["content"])
        for elem in msg.get("_ui", []):
            _render_ui_element(elem)

if prompt := st.chat_input("Say something..."):
    st.session_state.messages.append({"role": "user", "content": prompt})
    with st.chat_message("user"):
        st.write(prompt)

    with st.chat_message("assistant"):
        try:
            with st.status("Thinking...", expanded=False) as status:
                def _on_tool(name: str, args: dict) -> None:
                    status.update(label=_tool_label(name, args))
                    if "warehouse_id" in args and not st.session_state.get("warehouse_id"):
                        st.session_state["warehouse_id"] = args["warehouse_id"]

                content, ui_elements = run_agentic_loop(
                    st.session_state.messages,
                    on_tool_call=_on_tool,
                    warehouse_id=st.session_state.get("warehouse_id"),
                    _tool_cache=st.session_state.tool_cache,
                )
                status.update(label="Done", state="complete", expanded=False)
            response = st.write_stream(stream_response(content))
            for elem in ui_elements:
                _render_ui_element(elem)
        except RuntimeError as e:
            st.error(str(e))
            response = str(e)
            ui_elements = []
    # Store WITHOUT _ui for now; elements will be attached on the next rerun
    # so the history loop doesn't double-render what was just shown live.
    st.session_state.messages.append({"role": "assistant", "content": response})
    st.session_state["pending_ui_idx"] = len(st.session_state.messages) - 1
    st.session_state["pending_ui_data"] = ui_elements
    st.session_state.messages = trim_context(st.session_state.messages)
    _update_ctx_indicator()
