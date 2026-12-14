# Presentation Plan — Databricks Chatbot Demo

## Coursework requirements covered

| Requirement | Slide(s) |
|---|---|
| Screenshots show the app demo | 7, 8, 9 |
| Screenshots show the part of the main logic | 5, 6 |
| Evidence of chatbot replies and function calling | 8, 9 |

---

## Slide 1 — Title

**Databricks Chatbot Demo**

> A conversational agent that explores Unity Catalog data, runs SQL queries, and renders charts and ER diagrams — powered by Meta Llama 3.3 70B on Databricks.

*Course: Generative AI Foundations for Data Analytics Engineers*

---

## Slide 2 — Executive Summary

**What was built**
An agentic chatbot deployed as a Databricks App that lets a user explore their data warehouse through natural language. The user asks questions; the assistant decides which tools to call, calls them, and streams the answer back — including interactive tables, charts, and ER diagrams rendered directly in the UI.

**Why it matters**
Data analysts spend significant time writing boilerplate discovery SQL (`SHOW SCHEMAS`, `DESCRIBE TABLE`, `SELECT * LIMIT 10`). The assistant absorbs that toil and surfaces answers conversationally, without leaving the Databricks environment.

**Key numbers**
- 11 tools available to the LLM
- 2-level agentic loop (main agent + subagent via `run_task`)
- Automatic context trimming at ≈ 100 k tokens
- Deployed as a Databricks App — no extra infrastructure

---

## Slide 3 — Architecture Overview

```
┌──────────────────────────────────────────────────────┐
│                   Databricks App                     │
│                                                      │
│  ┌─────────────┐    ┌──────────────────────────────┐ │
│  │  app.py     │    │        logic.py               │ │
│  │  Streamlit  │───▶│  run_agentic_loop()           │ │
│  │  Chat UI    │    │  ┌──────────────────────────┐ │ │
│  │             │◀───│  │  _predict()  ──▶  LLM    │ │ │
│  │  st.chat_   │    │  │  Llama 3.3 70B           │ │ │
│  │  message    │    │  │  (Databricks Foundation  │ │ │
│  │  st.datafr- │    │  │   Model API / MLflow)    │ │ │
│  │  ame        │    │  └──────────────────────────┘ │ │
│  │  st.*_chart │    │  finish_reason == tool_calls?  │ │
│  │  Mermaid    │    │        │                      │ │
│  │  SVG        │    │        ▼                      │ │
│  └─────────────┘    │  ┌──────────────────────────┐ │ │
│                     │  │      tools.py             │ │ │
│                     │  │  execute_tool()           │ │ │
│                     │  │  • list_warehouses (SDK)  │ │ │
│                     │  │  • show_catalogs/schemas/ │ │ │
│                     │  │    tables / describe /    │ │ │
│                     │  │    select_data            │ │ │
│                     │  │  • search_tables          │ │ │
│                     │  │  • run_query              │ │ │
│                     │  │  • display_table          │ │ │
│                     │  │  • plot_chart             │ │ │
│                     │  │  • render_er_diagram      │ │ │
│                     │  └───────────┬───────────────┘ │ │
│                     └─────────────┼────────────────┘ │
└───────────────────────────────────┼──────────────────┘
                                    │
                        ┌───────────▼──────────┐
                        │  Databricks Workspace │
                        │  SQL Warehouse (JDBC) │
                        │  Unity Catalog        │
                        └──────────────────────┘
```

**Data flow for a single turn:**
1. User types a message → `app.py` appends it to `st.session_state.messages`
2. `run_agentic_loop()` prepends the system prompt and calls the LLM
3. LLM responds with `finish_reason: tool_calls` → loop executes each tool
4. Tool results are appended as `role: tool` messages → LLM called again
5. LLM produces final text → streamed word-by-word via `stream_response()`
6. Tables / charts / ER diagrams are rendered after the text via `ui_elements`

---

## Slide 4 — Tech Stack

| Layer | Technology |
|---|---|
| UI | Streamlit (chat widgets, dataframe, charts, HTML components) |
| LLM | Meta Llama 3.3 70B Instruct via Databricks Foundation Model API |
| LLM client | `mlflow.deployments.get_deploy_client("databricks")` |
| Data access | Databricks SDK (`WorkspaceClient`, Statement Execution API) |
| Auth | Databricks Apps automatic token injection (no env vars in prod) |
| Security | Custom ASGI CSP/CSRF middleware (`security.py`) |
| Deployment | Databricks Apps (`app.yaml`, `manifest.yaml`) |

---

## Slide 5 — The Agentic Loop (code)

> **[SCREENSHOT NEEDED]**  
> Open `chatbot/logic.py` in the editor.  
> Capture the `run_agentic_loop()` function — lines **190–284**.  
> Show the `while True:` loop, the `finish_reason == "tool_calls"` branch, and the `run_task` subagent delegation block.  
> Zoom so the key structure is readable (the `while True` / `if finish_reason` / `else` skeleton).

**What to highlight verbally:**
- The loop runs until `finish_reason != "tool_calls"` — the LLM drives termination
- `run_task` spawns a recursive `run_agentic_loop` call as a subagent (`_is_subagent=True`), keeping the main context clean
- `_tool_cache` avoids redundant `list_warehouses` calls within a session

---

## Slide 6 — Sentinel Pattern & UI Elements (code)

> **[SCREENSHOT NEEDED]**  
> Still in `chatbot/logic.py`, capture the sentinel-interception block inside the tool-call loop — roughly lines **252–268**:
> ```python
> if result.startswith(TABLE_SENTINEL):
>     ...
> elif result.startswith(CHART_SENTINEL):
>     ...
> elif result.startswith(DIAGRAM_SENTINEL):
>     ...
> ```

**What to highlight verbally:**
- Tools that produce UI output return a prefixed JSON string instead of plain text
- The loop strips the prefix and parks the payload in `ui_elements`; it sends a neutral placeholder string to the LLM so the LLM doesn't describe what it already rendered
- `app.py` iterates `ui_elements` after the text stream and dispatches: table → `st.dataframe`, chart → `st.*_chart`, diagram → Mermaid SVG via `mermaid.ink`

---

## Slide 7 — App Demo: Chat Interface

> **[SCREENSHOT NEEDED — 1 of 3]**  
> Run the app (`streamlit run chatbot/server.py`).  
> Take a full-page screenshot of the chat interface before any messages — shows the header, sidebar context indicator, and "Say something…" input box.

> **[SCREENSHOT NEEDED — 2 of 3]**  
> Type: *"What catalogs do I have?"*  
> Wait for the assistant to reply and render the table.  
> Screenshot the full chat window showing: the user message, the "Done ✓" status widget, the assistant text reply, and the `st.dataframe` table below it.

> **[SCREENSHOT NEEDED — 3 of 3]**  
> Click the "ℹ️ Help" popover in the top-right.  
> Screenshot the open popover showing the capabilities list.

---

## Slide 8 — Evidence of Function Calling

> **[SCREENSHOT NEEDED]**  
> Ask something that triggers multiple tool calls, e.g.:  
> *"List all schemas in catalog `<your_catalog>` and describe the tables in `<a_schema>`."*  
> While the response is loading, the status widget cycles through tool labels (`Listing schemas`, `Listing tables`, `Describing table: …`).  
> Screenshot the **status widget mid-flight** (expanded, showing the current tool label) — this is the clearest visual evidence of function calling.
>
> Alternatively, screenshot the browser DevTools Network tab showing the sequence of API calls, or add a one-line `st.write` debug line temporarily to print tool names as they fire.

**What to highlight verbally:**
- The LLM decides which tools to call and in what order — not hardcoded logic
- `on_tool_call` callback updates the status label live so the user sees progress
- Tool results are injected back into the message history as `role: tool` messages

---

## Slide 9 — Chatbot Replies in Action

> **[SCREENSHOT NEEDED — chart]**  
> Ask: *"Plot a bar chart of row counts per schema in catalog `<your_catalog>`."*  
> Screenshot the final assistant response: text summary + the rendered `st.bar_chart`.

> **[SCREENSHOT NEEDED — ER diagram]** *(optional but impressive)*  
> Ask: *"Draw an ER diagram for `<catalog.schema>`."*  
> Screenshot the rendered Mermaid ER diagram (the image inside the rounded box) and the "Mermaid code" expander below it.

---

## Slide 10 — Tool Inventory

| Tool | What it does |
|---|---|
| `list_warehouses` | Lists all SQL warehouses (ID, name, state, size, type) via Databricks SDK |
| `show_catalogs` | Runs `SHOW CATALOGS` and returns results as JSON |
| `show_schemas` | Runs `SHOW SCHEMAS IN <catalog>` |
| `show_tables` | Runs `SHOW TABLES IN <catalog>.<schema>` |
| `describe_table` | Runs `DESCRIBE TABLE <catalog>.<schema>.<table>` |
| `select_data` | Runs `SELECT * FROM … LIMIT n` for a raw row preview |
| `search_tables` | Searches `information_schema.tables` by name pattern across a whole catalog |
| `run_query` | Executes a custom SELECT / CTE query (aggregations, GROUP BY, etc.) |
| `display_table` | Sends a JSON array to the UI as an interactive `st.dataframe` |
| `plot_chart` | Renders a bar / line / area / scatter chart from JSON query results |
| `render_er_diagram` | Builds a Mermaid ER diagram from structured entity + relationship JSON |
| `run_task` *(meta-tool)* | Delegates multi-step work to a subagent; only the text summary returns to main context |

---

## Slide 11 — Security & Safety

**SQL injection prevention**
- All catalog / schema / table identifiers pass through `validate_identifier()` — only `[a-zA-Z0-9_]` allowed; anything else raises an error before the SQL is built
- LIMIT is validated to integers 1–100
- `run_query` only accepts `SELECT` and `WITH … SELECT` — no DDL, DML, or multi-statement

**Application security**
- `security.py` injects `Content-Security-Policy` and `X-Frame-Options` headers via ASGI middleware
- CSRF protection for all state-changing requests
- No secrets in code — auth is injected by Databricks Apps runtime

---

## Slide 12 — Key Design Decisions

**Why MLflow deploy client instead of the OpenAI SDK?**
Databricks Apps auto-inject workspace credentials. `mlflow.deployments.get_deploy_client("databricks")` picks them up transparently — no `DATABRICKS_TOKEN` env var management needed in production.

**Why a subagent for multi-step tasks?**
Charts and ER diagrams require 3–5 tool calls (describe → query → plot). Running them in the main loop would bloat the conversation history with intermediate tool results the LLM doesn't need. `run_task` delegates to a fresh context; only the final text summary comes back.

**Why sentinels instead of returning data directly?**
The LLM sees tool results as strings. Embedding rendered-output signals as prefixed strings lets the loop extract UI payloads without any special API or side-channel — the same `result` string carries both the LLM-visible placeholder and the UI payload in one value.

**Context trimming**
The LLM is called once to summarise old messages when the history exceeds ≈ 100 k tokens, then those messages are replaced with a single summary. This keeps long sessions alive without hitting the model's context limit.

---

## Slide 13 — Summary

**What was delivered**
- A fully agentic chatbot that browses, queries, and visualises Databricks Unity Catalog data through natural language
- Production-ready Databricks App with security middleware and automatic auth
- Clean separation of UI / agent loop / tools — each layer independently testable

**What was learned**
- Structuring an agentic loop so the LLM drives termination (not a fixed number of steps)
- The sentinel pattern as a lightweight way to pass structured UI payloads through a text-only tool-result channel
- Subagent delegation to keep the main context clean during multi-step tasks
- Databricks Foundation Model API + MLflow client for seamless workspace-integrated LLM access

---

## Screenshot capture checklist

| # | What | Where to capture | Slide |
|---|---|---|---|
| 1 | Empty chat UI | Running app, before first message | 7 |
| 2 | Chat reply with `st.dataframe` table | After asking "What catalogs do I have?" | 7 |
| 3 | Help popover open | Click ℹ️ Help | 7 |
| 4 | Status widget mid-flight (tool label cycling) | Multi-tool query in progress | 8 |
| 5 | Agentic loop `while True` block | `logic.py` lines 190–284 in editor | 5 |
| 6 | Sentinel interception block | `logic.py` lines 252–268 in editor | 6 |
| 7 | Bar chart rendered | After asking to plot data | 9 |
| 8 | ER diagram rendered *(optional)* | After asking for ER diagram | 9 |
