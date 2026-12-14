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
from logic import run_agentic_loop, stream_response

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

for msg in st.session_state.messages:
    with st.chat_message(msg["role"]):
        st.write(msg["content"])

if prompt := st.chat_input("Say something..."):
    st.session_state.messages.append({"role": "user", "content": prompt})
    with st.chat_message("user"):
        st.write(prompt)

    _CHART_FNS = {
        "bar": st.bar_chart,
        "line": st.line_chart,
        "area": st.area_chart,
        "scatter": st.scatter_chart,
    }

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
            if elem.get("title"):
                st.caption(elem["title"])
            mermaid_code = elem["mermaid_code"]
            b64 = base64.urlsafe_b64encode(mermaid_code.encode()).decode()
            ink_url = f"https://mermaid.ink/svg/{b64}"
            live_state = json.dumps({"code": mermaid_code, "mermaid": {"theme": "neutral"}})
            live_b64 = base64.urlsafe_b64encode(live_state.encode()).decode()
            live_url = f"https://mermaid.live/view#base64:{live_b64}"
            st.markdown(
                f'<a href="{live_url}" target="_blank"'
                ' title="Click to open full interactive view in mermaid.live">'
                f'<img src="{ink_url}" style="max-width:100%;height:auto;">'
                "</a>",
                unsafe_allow_html=True,
            )
            with st.expander("Mermaid code — open in editor or copy"):
                st.code(mermaid_code, language=None)

    with st.chat_message("assistant"):
        try:
            with st.spinner("Thinking..."):
                content, ui_elements = run_agentic_loop(st.session_state.messages)
            response = st.write_stream(stream_response(content))
            for elem in ui_elements:
                _render_ui_element(elem)
        except RuntimeError as e:
            st.error(str(e))
            response = str(e)
    st.session_state.messages.append({"role": "assistant", "content": response})
