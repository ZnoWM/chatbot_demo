# --- diagnostics bootstrap: install crash/exception logging before app code ---
import os as _diag_os
import sys as _diag_sys

_diag_dir = _diag_os.path.dirname(_diag_os.path.abspath(__file__))
if _diag_dir not in _diag_sys.path:
    _diag_sys.path.insert(0, _diag_dir)
import app_diagnostics  # noqa: E402

app_diagnostics.install_diagnostics()
# --- end diagnostics bootstrap ---

import json
import pandas as pd
import streamlit as st
import streamlit.components.v1 as components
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
            fn = _CHART_FNS.get(elem["chart_type"], st.bar_chart)
            fn(df, x=elem["x_column"], y=elem["y_columns"], use_container_width=True)
        elif t == "diagram":
            if elem.get("title"):
                st.caption(elem["title"])
            mermaid_code = elem["mermaid_code"]
            js_code = json.dumps(mermaid_code)
            mermaid_safe = mermaid_code.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            html = (
                "<style>"
                "body{margin:0;background:#fff;font-family:sans-serif}"
                "#tb{display:flex;gap:6px;padding:6px 10px;background:#f5f5f5;"
                "border-bottom:1px solid #e0e0e0;align-items:center}"
                "#tb button{padding:3px 10px;border:1px solid #bbb;border-radius:4px;"
                "cursor:pointer;background:#fff;font-size:12px}"
                "#tb button:hover{background:#e8e8e8}"
                "#hint{font-size:11px;color:#999;margin-left:auto}"
                "#wrap{width:100%;height:calc(100vh - 40px);overflow:hidden;cursor:grab}"
                "#wrap:active{cursor:grabbing}"
                "</style>"
                "<div id='tb'>"
                "<button onclick='pz&&pz.zoomIn()'>＋</button>"
                "<button onclick='pz&&pz.zoomOut()'>－</button>"
                "<button onclick=\"pz&&(pz.resetZoom(),pz.center())\">⟲ Fit</button>"
                "<button onclick='saveSvg()'>⬇ SVG</button>"
                "<button onclick='copyMermaid()' id='cm'>⎘ Mermaid</button>"
                "<button onclick='copySvg2()' id='cs'>⎘ SVG</button>"
                "<span id='hint'>scroll to zoom · drag to pan</span>"
                "</div>"
                f"<div id='wrap'><div class='mermaid'>{mermaid_safe}</div></div>"
                "<script src='https://cdn.jsdelivr.net/npm/mermaid/dist/mermaid.min.js'></script>"
                "<script src='https://cdn.jsdelivr.net/npm/svg-pan-zoom@3.6.1/dist/svg-pan-zoom.min.js'></script>"
                "<script>"
                f"var pz,CODE={js_code};"
                "mermaid.initialize({startOnLoad:false,theme:'neutral',er:{layoutDirection:'LR'}});"
                "mermaid.run({nodes:Array.from(document.querySelectorAll('.mermaid'))}).then(function(){"
                "  setTimeout(function(){"
                "    var s=document.querySelector('#wrap svg');"
                "    if(!s)return;"
                "    s.style.width='100%';s.style.height='100%';"
                "    pz=svgPanZoom(s,{zoomEnabled:true,panEnabled:true,controlIconsEnabled:false,"
                "      fit:true,center:true,minZoom:0.05,maxZoom:20});"
                "    window.addEventListener('resize',function(){pz.resize();pz.fit();pz.center();});"
                "  },100);"
                "});"
                "function saveSvg(){"
                "  var s=document.querySelector('svg');if(!s)return;"
                "  var d=new XMLSerializer().serializeToString(s);"
                "  var b=new Blob([d],{type:'image/svg+xml'});"
                "  var u=URL.createObjectURL(b);"
                "  var a=document.createElement('a');a.href=u;a.download='er-diagram.svg';"
                "  document.body.appendChild(a);a.click();document.body.removeChild(a);"
                "  URL.revokeObjectURL(u);"
                "}"
                "function copyMermaid(){"
                "  navigator.clipboard.writeText(CODE).then(function(){"
                "    var b=document.getElementById('cm');"
                "    b.textContent='✓ Copied';"
                "    setTimeout(function(){b.textContent='⎘ Mermaid';},2000);"
                "  });"
                "}"
                "function copySvg2(){"
                "  var s=document.querySelector('svg');if(!s)return;"
                "  var d=new XMLSerializer().serializeToString(s);"
                "  navigator.clipboard.writeText(d).then(function(){"
                "    var b=document.getElementById('cs');"
                "    b.textContent='✓ Copied';"
                "    setTimeout(function(){b.textContent='⎘ SVG';},2000);"
                "  });"
                "}"
                "</script>"
            )
            components.html(html, height=650, scrolling=False)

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
