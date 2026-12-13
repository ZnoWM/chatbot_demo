# --- diagnostics bootstrap: install crash/exception logging before app code ---
import os as _diag_os
import sys as _diag_sys

_diag_dir = _diag_os.path.dirname(_diag_os.path.abspath(__file__))
if _diag_dir not in _diag_sys.path:
    _diag_sys.path.insert(0, _diag_dir)
import app_diagnostics  # noqa: E402

app_diagnostics.install_diagnostics()
# --- end diagnostics bootstrap ---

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

    with st.chat_message("assistant"):
        with st.spinner("Thinking..."):
            content, tables, charts = run_agentic_loop(st.session_state.messages)
        response = st.write_stream(stream_response(content))
        for table in tables:
            st.dataframe(table, use_container_width=True)
        for chart in charts:
            if chart.get("title"):
                st.caption(chart["title"])
            df = pd.DataFrame(chart["data"])
            fn = _CHART_FNS.get(chart["chart_type"], st.bar_chart)
            fn(df, x=chart["x_column"], y=chart["y_columns"], use_container_width=True)
    st.session_state.messages.append({"role": "assistant", "content": response})
