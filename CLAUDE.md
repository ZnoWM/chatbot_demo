# CLAUDE.md

## Project

Streamlit chatbot demo deployed on Databricks Apps. The app renders a chat UI backed by **Meta Llama 3.3 70B** (`databricks-meta-llama-3-3-70b-instruct`) served via the Databricks Foundation Model API. Responses stream token by token using `st.write_stream`. Full conversation history is passed to the model on every turn.

## Structure

- `chatbot/app.py` — Streamlit page (chat UI, session state, streaming display)
- `chatbot/logic.py` — LLM interaction: agentic loop (`predict` + tool execution) and word-by-word streaming of the final answer
- `chatbot/tools.py` — SQL tools (`show_catalogs`, `show_schemas`, `show_tables`, `describe_table`, `select_data`), tool definitions for the LLM, and `execute_tool` dispatcher
- `chatbot/server.py` — Entry point; wraps `app.py` with ASGI security middleware
- `chatbot/security.py` — CSP/CSRF middleware for Databricks Apps
- `chatbot/app_diagnostics.py` — Crash/hang logging bootstrap
- `chatbot/manifest.yaml` — Databricks Apps metadata (name, description)
- `chatbot/app.yaml` — Launch command (`streamlit run server.py`)
- `chatbot/requirements.txt` — Dependencies: `streamlit`, `mlflow`, `databricks-sdk` (all pre-installed on Databricks runtime)
- `tests/test_logic.py` — Unit tests for the agentic loop in `stream_llm_response`
- `tests/test_tools.py` — Unit tests for SQL injection validation and `execute_tool` dispatcher
- `tests/` — Test folder (run with `.venv/bin/python -m pytest tests/ -v`)

## Architecture

- LLM calls go through `logic.py` so they can be tested without a Streamlit context.
- `get_client()` reads `DATABRICKS_TOKEN` and `DATABRICKS_HOST` from the environment (injected automatically by Databricks Apps).
- `mlflow.deployments.get_deploy_client("databricks")` is used instead of the OpenAI client — it picks up Databricks Apps' automatic auth (no `DATABRICKS_TOKEN` / `DATABRICKS_HOST` env vars needed).
- `predict_stream(endpoint, inputs)` is used for streaming; each chunk is a dict `{"choices": [{"delta": {"content": "..."}}]}`.
- The system prompt is defined as `SYSTEM_PROMPT` in `logic.py` and prepended to every request. It is not stored in session state. **Keep `SYSTEM_PROMPT` updated whenever the agent's purpose or scope changes.**
- **Agentic loop**: `run_agentic_loop(messages, on_tool_call=None, warehouse_id=None)` calls `_predict` in a loop. When `finish_reason == "tool_calls"`, it fires the optional `on_tool_call(name, args)` callback (used by `app.py` to update the `st.status` label), executes the tool via `execute_tool`, and appends the result as a `tool` message. The final text answer is streamed word by word.
- **Warehouse caching**: the first warehouse ID seen in any tool call argument is stored in `st.session_state["warehouse_id"]`. On subsequent turns it is passed as `warehouse_id` to `run_agentic_loop`, which appends it to the system prompt so the LLM skips `list_warehouses`.
- **Context trimming**: after every assistant turn, `trim_context(messages)` checks the total character length. If it exceeds `_TRIM_THRESHOLD_CHARS` (≈ 200 k tokens) and there are more than `_TRIM_KEEP_LAST` (20) messages, it calls the LLM once to summarise the oldest messages, replaces them with a single summary message, and keeps the most recent 20 messages intact. On any LLM failure, messages are returned unchanged.
- **SQL injection protection**: all SQL identifiers (catalog, schema, table) are validated by `validate_identifier` in `tools.py` — only `[a-zA-Z0-9_]` allowed. LIMIT is validated by `validate_limit` (integer, 1–100). Do not bypass these when adding new tools.
- **Warehouse ID is in-context memory, not config.** There is no `DATABRICKS_WAREHOUSE_ID` env var. All SQL tools take `warehouse_id` as an explicit parameter. The system prompt instructs the LLM to call `list_warehouses` on first use, pick a running warehouse, and pass its ID to every subsequent SQL call. The ID lives in the conversation context for the session.
- **Tool inventory**: `list_warehouses` (SDK, no args), `search_tables` (search tables/schemas by name pattern within a catalog; uses `information_schema.tables`), `show_catalogs`, `show_schemas`, `show_tables`, `describe_table`, `select_data` (raw row preview), `run_query` (custom SELECT/CTE with aggregation), `display_table` (renders JSON as `st.dataframe`), `plot_chart` (renders JSON as a Streamlit chart — bar/line/area/scatter — only on explicit user request), `render_er_diagram` (builds Mermaid ER diagram from structured JSON schema; only on explicit user request).
- **Chart building flow**: LLM calls `describe_table` → writes aggregation SQL → `run_query` → `plot_chart`. `run_query` only allows SELECT and WITH…SELECT; all other statements return an error.
- **ER diagram flow**: LLM calls `describe_table` on each relevant table → passes structured `entities` and `relationships` arrays to `render_er_diagram`. Python builds the Mermaid code via `_build_er_mermaid`; the LLM never writes Mermaid syntax directly. Cardinality is specified as a string enum (`one_to_many`, `one_to_many_required`, `one_to_one`, `many_to_many`) mapped to Mermaid notation by `_CARDINALITY_MAP`.
- **Sentinel pattern**: `display_table` → `TABLE_SENTINEL+json`, `plot_chart` → `CHART_SENTINEL+json`, `render_er_diagram` → `DIAGRAM_SENTINEL+json`. `run_agentic_loop` intercepts all three, wraps each in `{"type": ..., ...}` and appends to `ui_elements` in call order, sends a placeholder string to the LLM. Returns `(content, ui_elements: list[dict])`. `app.py` iterates `ui_elements` and dispatches: `"table"` → `st.dataframe`, `"chart"` → `st.*_chart` via `_CHART_FNS`, `"diagram"` → Mermaid rendered via `st.components.v1.html` with cdn.jsdelivr.net Mermaid JS (theme: neutral).
- **Adding a new tool**: add the Python function in `tools.py`, add its definition to `TOOL_DEFINITIONS`, register it in `execute_tool`, add tests in `test_tools.py`, and update the help popover in `app.py`.
- `st.session_state.messages` stores the full history in OpenAI message format (`{"role": ..., "content": ...}`) and is passed to the model on every turn.

## Instructions

- All code changes must be covered by a new or updated test in `tests/`.
- After every code change: check syntax (`python -m py_compile <file>`) and run all tests (`python -m pytest tests/`).
- All serious changes (new features, architecture decisions, added dependencies, changed behavior) must be documented in `CLAUDE.md`.
- When the agent's role or capabilities change, update `SYSTEM_PROMPT` in `chatbot/logic.py`, the help popover content in `chatbot/app.py`, and reflect the change in this file.
