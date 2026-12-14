---
marp: true
theme: default
paginate: true
html: true
style: |
  :root {
    --color-accent: #E8471C;
    --color-dark:   #1B1F23;
    --color-light:  #F9FAFB;
  }
  section {
    font-family: 'Segoe UI', Arial, sans-serif;
    font-size: 21px;
    color: #1F2937;
  }
  section.lead {
    background: var(--color-dark);
    color: #ffffff;
    text-align: center;
  }
  section.lead h1 {
    color: var(--color-accent);
    font-size: 2em;
    margin-bottom: 0.2em;
  }
  section.lead h2 {
    color: #ffffff;
    font-size: 1.3em;
    border: none;
  }
  section.lead p, section.lead li { color: #9CA3AF; }
  section.divider {
    background: var(--color-accent);
    color: #ffffff;
    text-align: center;
    display: flex;
    flex-direction: column;
    justify-content: center;
  }
  section.divider h1, section.divider h2 { color: #ffffff; border: none; }
  h1 { color: var(--color-dark); font-size: 1.5em; }
  h2 { color: #374151; border-bottom: 2px solid var(--color-accent); padding-bottom: 4px; }
  code { background: #F3F4F6; color: #1F2937; padding: 2px 5px; border-radius: 3px; font-size: 0.88em; }
  pre code { background: #1e1e2e; color: #cdd6f4; }
  table { font-size: 0.82em; width: 100%; }
  th { background: #F3F4F6; }
  strong { color: var(--color-accent); }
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
An agentic chatbot deployed as a Databricks App. The user asks questions in natural language; the assistant decides which tools to call, executes them, and streams the answer back — including interactive tables, charts, and ER diagrams rendered directly in the UI.

<br>

| | |
|---|---|
| **LLM** | Meta Llama 3.3 70B via Databricks Foundation Model API |
| **Tools available** | 11 — catalog browsing, SQL queries, charts, ER diagrams |
| **Agentic depth** | 2 levels — main agent + subagent via `run_task` |
| **Context budget** | ≈ 100 k tokens with automatic trimming |
| **Infrastructure** | Zero — Databricks App with automatic auth injection |

---

## Architecture

```
  User message
       │
       ▼
  ┌──────────┐    ┌────────────────────────────────┐
  │  app.py  │    │            logic.py             │
  │          │───▶│  run_agentic_loop()             │
  │  Chat UI │    │  ┌──────────────────────────┐  │
  │          │◀───│  │  while True:             │  │
  │ dataframe│    │  │    _predict(LLM)         │  │
  │ charts   │    │  │    finish_reason ==      │  │
  │ diagrams │    │  │    "tool_calls" ?        │  │
  └──────────┘    │  └───────────┬──────────────┘  │
                  └──────────────┼─────────────────┘
                                 │
                                 ▼
                          ┌────────────┐
                          │  tools.py  │
                          │  SQL wh.   │
                          │  SDK       │
                          └────────────┘
```

Streamlit → agentic loop → LLM picks tools → SQL warehouse / SDK → results stream back

---

## Tech Stack

| Layer | Technology |
|---|---|
| UI | Streamlit — chat, `st.dataframe`, `st.*_chart`, HTML components |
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

![bg right:62%](images/slide 7-1.png)

<br>

- Sidebar: **live context window** usage bar
- Top right: **Help** popover
- Bottom: `Say something…` input

Clean starting state — no conversation history, 0 / 100,000 tokens used

---

## App Interface — Help Popover

![bg right:55%](images/slide 7-3.png)

<br>

Accurate capability list:

- Catalog & Metadata
- SQL Warehouses
- Data Preview & Queries
- Visualizations *(explicit request)*
- Tips on qualified names and name resolution

---

## Chatbot Reply — Structured Table

![bg contain](images/slide 7-2.png)

---

<!-- _class: divider -->

# Function Calling

---

## Function Calling — Live Status

**Prompt:** *"Make a chart with sales for 2024 from bakehouse schema grouped by days"*

The LLM delegated to a **subagent** (`run_task`). Status widget updated live as each tool fired:

<br>

![width:860px](images/slide 8-1.png)

![width:860px](images/slide 8-2.png)

![width:860px](images/slide 8-3.png)

<br>

`↳` prefix = subagent call. Main context only receives the final text summary.

---

## Result — Line Chart

![bg contain](images/slide 8-4 chart.png)

---

<!-- _class: divider -->

# More Visualizations

---

## Bar Chart — Tables per Schema

![bg contain](images/slide 9-1.png)

---

## ER Diagram — Bakehouse Schema

![bg contain](images/slide 9-2.png)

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

![bg right:63%](images/slide 5-1.png)

**`run_agentic_loop()`**

- Runs until `finish_reason != "tool_calls"` — **LLM drives termination**
- `run_task` spawns a recursive subagent with `_is_subagent=True`
- `_tool_cache` avoids redundant `list_warehouses` calls per session
- Subagent has no conversation history — task must include fully-qualified names

---

## Sentinel Pattern — `logic.py`

![bg right:60%](images/slide 6-1.png)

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
When history exceeds ≈ 100 k tokens the LLM summarises the oldest messages in one call, then they are replaced by a single summary message.

---

<!-- _class: lead -->

## Summary

<br>

**Delivered**
Fully agentic chatbot over Unity Catalog — natural language in,
tables / charts / ER diagrams out, deployed as a Databricks App.

<br>

**Learned**
- Structuring an agentic loop so the **LLM drives termination**
- Sentinel pattern for passing UI payloads through a text-only channel
- Subagent delegation to keep the main context clean
- Databricks Foundation Model API + MLflow for seamless workspace auth
