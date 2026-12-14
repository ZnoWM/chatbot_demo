# Databricks Chatbot Demo

A Streamlit chatbot deployed on Databricks Apps. It lets you explore your Unity Catalog data — browse objects, run queries, plot charts, and draw ER diagrams — through a conversational interface backed by **Meta Llama 3.3 70B**.

## What it does

| Capability | How |
|---|---|
| Browse catalogs, schemas, tables | `SHOW CATALOGS / SCHEMAS / TABLES` via SQL warehouse |
| Describe table columns and types | `DESCRIBE TABLE` |
| Search tables by name pattern | `information_schema.tables` LIKE search across a whole catalog |
| Preview rows | `SELECT * FROM … LIMIT n` |
| Run custom SELECT / CTE queries | Statement Execution API |
| Render interactive tables | `st.dataframe` |
| Plot bar / line / area / scatter charts | LLM writes aggregation SQL → `st.bar_chart` / `st.line_chart` / … |
| Draw ER diagrams | LLM calls `describe_table` on each table → Python builds Mermaid code → rendered as SVG |
| List SQL warehouses | Databricks SDK `warehouses.list()` |

## Architecture

```
app.py          Streamlit UI — chat loop, tool-call status widget, chart/table/diagram rendering
logic.py        Agentic loop — calls the LLM, dispatches tool calls, manages context trimming
tools.py        SQL tools, chart/table/diagram tool functions, identifier validation
server.py       ASGI entry point — wraps app.py with security middleware
security.py     CSP / CSRF middleware for Databricks Apps
```

**Agentic loop** (`logic.py:run_agentic_loop`):
1. Sends full conversation history + system prompt to the LLM.
2. When `finish_reason == "tool_calls"`, executes the tool and appends the result.
3. Multi-step work (charts, ER diagrams, schema exploration spanning multiple tables) is delegated to a **subagent** via `run_task` — only the text summary returns to the main context, keeping it clean.
4. Repeats until the LLM produces a final text answer, which is streamed word by word.

**Sentinel pattern**: `display_table`, `plot_chart`, and `render_er_diagram` return a prefixed JSON string (`__TABLE__:`, `__CHART__:`, `__DIAGRAM__:`). The agentic loop intercepts these, strips them from the LLM-visible result (replacing with a placeholder string), and collects them as `ui_elements`. After streaming the text answer, `app.py` renders each element in order.

**SQL safety**: all identifiers (catalog, schema, table names) pass through `validate_identifier` — only `[a-zA-Z0-9_]` allowed. LIMIT is validated to 1–100. `run_query` only accepts `SELECT` and `WITH … SELECT`.

**Context trimming**: when the conversation exceeds ≈ 100 k tokens the LLM summarises the oldest messages into a single summary message, keeping the most recent 20 messages intact.

## Project structure

```
chatbot/
  app.py               Streamlit page
  logic.py             LLM interaction and agentic loop
  tools.py             SQL tools and UI tool functions
  server.py            ASGI entry point
  security.py          CSP/CSRF middleware
  app_diagnostics.py   Crash/hang logging bootstrap
  manifest.yaml        Databricks Apps metadata
  app.yaml             Launch command
  requirements.txt     Dependencies

tests/
  test_logic.py        Unit tests for the agentic loop
  test_tools.py        Unit tests for SQL tools and validation
```

## Running locally

```bash
python -m venv .venv
source .venv/bin/activate
pip install streamlit mlflow databricks-sdk

export DATABRICKS_HOST=https://<your-workspace>.azuredatabricks.net
export DATABRICKS_TOKEN=<your-pat>

streamlit run chatbot/server.py
```

## Running tests

```bash
.venv/bin/python -m pytest tests/ -v
```

## Deployment

The app is deployed as a **Databricks App**. `DATABRICKS_HOST` and `DATABRICKS_TOKEN` are injected automatically — no manual env vars needed in production. The launch command is defined in `chatbot/app.yaml`.

## Adding a new tool

1. Add the Python function in `tools.py`.
2. Add its definition to `TOOL_DEFINITIONS`.
3. Register it in `execute_tool`.
4. Add tests in `tests/test_tools.py`.
5. Update the help popover in `chatbot/app.py` if it's user-visible.
6. Update `SYSTEM_PROMPT` in `chatbot/logic.py` if the LLM needs guidance on when to call it.
7. Document the change in `CLAUDE.md`.
