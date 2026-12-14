---
marp: true
theme: default
paginate: true
html: true
style: |
  :root {
    --accent:  #E8471C;
    --dark:    #1B1F23;
    --light:   #F9FAFB;
    --text:    #1F2937;
    --sub:     #6B7280;
  }
  section {
    font-family: 'Segoe UI', Arial, sans-serif;
    font-size: 21px;
    color: var(--text);
    background: #ffffff;
  }
  h1 { color: var(--dark); font-size: 1.5em; }
  h2 { color: #374151; border-bottom: 2px solid var(--accent); padding-bottom: 4px; margin-bottom: 0.6em; }
  code { background: #F3F4F6; color: var(--dark); padding: 2px 6px; border-radius: 3px; font-size: 0.87em; }
  pre code { background: #1e1e2e; color: #cdd6f4; }
  table { font-size: 0.82em; width: 100%; }
  th { background: #F3F4F6; }
  strong { color: var(--accent); }
  section.lead {
    background: var(--dark);
    color: #ffffff;
    display: flex;
    flex-direction: column;
    justify-content: center;
    align-items: center;
    text-align: center;
  }
  section.lead h1 { color: var(--accent); font-size: 2em; border: none; }
  section.lead h2 { color: #E5E7EB; border: none; font-size: 1.25em; }
  section.lead p, section.lead li { color: #9CA3AF; }
  section.lead strong { color: #FB923C; }
  section.divider {
    background: var(--accent);
    color: #ffffff;
    display: flex;
    flex-direction: column;
    justify-content: center;
    align-items: center;
    text-align: center;
  }
  section.divider h1, section.divider h2 { color: #ffffff; border: none; font-size: 2em; }
  section.full img { object-fit: contain; }
---

<!-- _class: lead -->

# Databricks Chatbot Demo

## Generative AI Foundations for Data Analytics Engineers

<br>

Conversational agent for Unity Catalog
powered by **Meta Llama 3.3 70B** on Databricks Apps

---

## Executive Summary

**What was built**
An agentic chatbot deployed as a Databricks App. The user asks questions in natural language; the assistant decides which tools to call, executes them, and streams the answer back — including interactive tables, charts, and ER diagrams.

<br>

| | |
|---|---|
| **LLM** | Meta Llama 3.3 70B — Databricks Foundation Model API |
| **Tools available to the LLM** | 11 — catalog browsing, SQL queries, charts, ER diagrams |
| **Agentic depth** | 2 levels — main agent + subagent via `run_task` |
| **Context budget** | ≈ 100 k tokens with automatic trimming |
| **Infrastructure** | Zero — Databricks App with automatic auth injection |

---

## Architecture

![bg contain](images/architecture.png)

---

## Tech Stack

| Layer | Technology |
|---|---|
| UI | Streamlit — `st.chat_message`, `st.dataframe`, `st.*_chart`, HTML components |
| LLM | Meta Llama 3.3 70B Instruct — Databricks Foundation Model API |
| LLM client | `mlflow.deployments.get_deploy_client("databricks")` |
| Data access | Databricks SDK `WorkspaceClient` — Statement Execution API |
| Auth | Databricks Apps automatic token injection — no env vars in production |
| Security | Custom ASGI middleware — CSP headers + CSRF protection |
| Deployment | Databricks Apps — `app.yaml` + `manifest.yaml` |

---

<!-- _class: divider -->

# App Demo

---

## App Interface — Empty State

![bg right:62%](images/slide%207-1.png)

<br>

- Sidebar: **live context window** usage bar
- Top right: **Help** popover with full capability list
- Bottom: `Say something…` input

Clean starting state — 0 / 100,000 tokens used

---

## App Interface — Help Popover

![bg right:52%](images/slide%207-3.png)

<br>

Accurate capability list:

- Catalog & Metadata
- SQL Warehouses (auto-detected)
- Data Preview & Queries
- Visualizations *(explicit request only)*
- Tips on qualified names and name resolution

---

## Chatbot Reply — Structured Table

![bg contain](images/slide%207-2.png)

---

<!-- _class: divider -->

# Function Calling

---

## Function Calling — Live Status

**Prompt:** *"Make a chart with sales for 2024 from bakehouse schema grouped by days"*

The LLM delegated the whole task to a **subagent** via `run_task`. The status widget updated live as each tool fired:

<br>

![width:860px](images/slide%208-1.png)

![width:860px](images/slide%208-2.png)

![width:860px](images/slide%208-3.png)

<br>

`↳` prefix = subagent call. Main context only receives the final text summary.

---

## Function Calling — Final Result

![bg contain](images/slide%208-4%20chart.png)

---

<!-- _class: divider -->

# More Visualizations

---

## Bar Chart — Tables per Schema

![bg contain](images/slide%209-1.png)

---

## ER Diagram — Bakehouse Schema

![bg contain](images/slide%209-2.png)

---

## Tool Inventory

| Tool | Purpose |
|---|---|
| `list_warehouses` | List SQL warehouses — ID, name, state, size, type |
| `show_catalogs` | `SHOW CATALOGS` |
| `show_schemas` | `SHOW SCHEMAS IN <catalog>` |
| `show_tables` | `SHOW TABLES IN <catalog>.<schema>` |
| `describe_table` | Column names, types, comments |
| `search_tables` | `information_schema.tables` LIKE search across a whole catalog |
| `select_data` | `SELECT * LIMIT n` raw row preview |
| `run_query` | Custom SELECT / CTE with aggregations |
| `display_table` | Render JSON as interactive `st.dataframe` |
| `plot_chart` | Bar / line / area / scatter chart |
| `render_er_diagram` | Mermaid ER diagram from entity + FK JSON |
| `run_task` *(meta)* | Delegate multi-step work to a subagent |

---

<!-- _class: divider -->

# Main Logic

---

## The Agentic Loop — `logic.py`

![bg right:63%](images/slide%205-1.png)

**`run_agentic_loop()`**

- Runs until `finish_reason != "tool_calls"` — **LLM drives termination**
- `run_task` spawns a recursive subagent with `_is_subagent=True`
- `_tool_cache` avoids redundant `list_warehouses` calls per session
- Subagent has no history — task must include fully-qualified names

---

## Sentinel Pattern — `logic.py`

![bg right:60%](images/slide%206-1.png)

**UI output via prefixed strings**

Each display tool returns JSON with a prefix:
- `__TABLE__:` → `st.dataframe`
- `__CHART__:` → `st.*_chart`
- `__DIAGRAM__:` → Mermaid SVG

Loop intercepts the prefix, parks the payload in `ui_elements`, sends the LLM a neutral placeholder string — **context stays clean**.

---

## Key Design Decisions

**MLflow deploy client instead of OpenAI SDK**
Databricks Apps auto-inject workspace credentials. `get_deploy_client("databricks")` picks them up — no token management in production.

**Subagent for multi-step tasks**
Charts and ER diagrams need 3–5 tool calls. `run_task` delegates to a fresh context; only the text summary returns, keeping the main history small.

**SQL safety**
All identifiers pass `validate_identifier()` — only `[a-zA-Z0-9_]` allowed. `run_query` accepts only `SELECT` and `WITH … SELECT`. No DDL, no DML.

**Context trimming**
When history exceeds ≈ 100 k tokens the LLM summarises the oldest messages in one call, replacing them with a single summary message.

---

<!-- _class: lead -->

## Summary

<br>

<div style="display:inline-block; text-align:left; max-width:720px;">

**Delivered**
Fully agentic chatbot over Unity Catalog — natural language in,
tables / charts / ER diagrams out, deployed as a Databricks App.

<br>

**Learned**
LLM-driven loop termination &nbsp;·&nbsp; sentinel pattern for UI payloads
&nbsp;·&nbsp; subagent delegation &nbsp;·&nbsp; Databricks Foundation Model API + MLflow auth

</div>

<br><br>

🔗 [github.com/ZnoWM/chatbot_demo](https://github.com/ZnoWM/chatbot_demo)
