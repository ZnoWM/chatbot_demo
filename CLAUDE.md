# CLAUDE.md

## Project

Streamlit chatbot demo deployed on Databricks Apps. The app renders a chat UI backed by **Meta Llama 3.3 70B** (`databricks-meta-llama-3-3-70b-instruct`) served via the Databricks Foundation Model API. Responses stream token by token using `st.write_stream`. Full conversation history is passed to the model on every turn.

## Structure

- `chatbot/app.py` — Streamlit page (chat UI, session state, streaming display)
- `chatbot/logic.py` — LLM logic: `get_client()` and `stream_llm_response(messages)` using the OpenAI-compatible Databricks endpoint
- `chatbot/server.py` — Entry point; wraps `app.py` with ASGI security middleware
- `chatbot/security.py` — CSP/CSRF middleware for Databricks Apps
- `chatbot/app_diagnostics.py` — Crash/hang logging bootstrap
- `chatbot/manifest.yaml` — Databricks Apps metadata (name, description)
- `chatbot/app.yaml` — Launch command (`streamlit run server.py`)
- `chatbot/requirements.txt` — Dependencies: `streamlit`, `mlflow` (mlflow is pre-installed on Databricks runtime)
- `tests/test_logic.py` — Unit tests for `stream_llm_response` (OpenAI client mocked)
- `tests/` — Test folder (run with `.venv/bin/python -m pytest tests/ -v`)

## Architecture

- LLM calls go through `logic.py` so they can be tested without a Streamlit context.
- `get_client()` reads `DATABRICKS_TOKEN` and `DATABRICKS_HOST` from the environment (injected automatically by Databricks Apps).
- `mlflow.deployments.get_deploy_client("databricks")` is used instead of the OpenAI client — it picks up Databricks Apps' automatic auth (no `DATABRICKS_TOKEN` / `DATABRICKS_HOST` env vars needed).
- `predict_stream(endpoint, inputs)` is used for streaming; each chunk is a dict `{"choices": [{"delta": {"content": "..."}}]}`.
- The system prompt is defined as `SYSTEM_PROMPT` in `logic.py` and prepended to every request. It is not stored in session state. **Keep `SYSTEM_PROMPT` updated whenever the agent's purpose or scope changes.**
- `st.session_state.messages` stores the full history in OpenAI message format (`{"role": ..., "content": ...}`) and is passed to the model on every turn.

## Instructions

- All code changes must be covered by a new or updated test in `tests/`.
- After every code change: check syntax (`python -m py_compile <file>`) and run all tests (`python -m pytest tests/`).
- All serious changes (new features, architecture decisions, added dependencies, changed behavior) must be documented in `CLAUDE.md`.
- When the agent's role or capabilities change, update `SYSTEM_PROMPT` in `chatbot/logic.py`, the help popover content in `chatbot/app.py`, and reflect the change in this file.
