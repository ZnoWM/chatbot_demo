import json
import re
import time

from mlflow.deployments import get_deploy_client

from tools import TOOL_DEFINITIONS, TABLE_SENTINEL, CHART_SENTINEL, DIAGRAM_SENTINEL, execute_tool

MODEL = "databricks-meta-llama-3-3-70b-instruct"

SYSTEM_PROMPT = (
    "You are a Databricks assistant. Help users explore Unity Catalog data: "
    "catalogs, schemas, tables, SQL warehouses. Be concise and precise. "
    "Use full qualified names (catalog.schema.table) where relevant. "
    "Name resolution: if a catalog, schema, or table name the user provided does not exist, "
    "call the appropriate listing tool (show_catalogs, show_schemas, show_tables) to find the closest match. "
    "For read-only operations (describe, query, diagram, preview): silently substitute the closest match and proceed — "
    "do not ask for confirmation, just use it. "
    "For any write or destructive operation: stop and ask 'I couldn't find X — did you mean Y?' before doing anything. "
    "Format responses in Markdown. "
    "Each reply addresses ONLY the current user request — never volunteer results, "
    "tables, charts, or diagrams from previous turns unless explicitly asked again. "
    "DISPLAY RULE — this is mandatory: whenever show_catalogs, show_schemas, show_tables, "
    "list_warehouses, search_tables, select_data, or run_query returns data as the direct answer "
    "to the user's request, you MUST call display_table with the raw JSON before writing any text. "
    "Never enumerate or list items in your text reply — the rendered table is the only format for structured data. "
    "After calling display_table write exactly one brief sentence and nothing else. "
    "The sole exceptions where you must NOT call display_table: "
    "describe_table output used to build a chart or ER diagram, "
    "and run_query output piped to plot_chart. "
    "Call plot_chart only when the user explicitly asks to plot or visualize data. "
    "When building a chart: (1) call describe_table on relevant tables to learn column names and types "
    "(do NOT display_table this — it is internal), "
    "(2) write a SQL query with appropriate aggregation (GROUP BY, COUNT, SUM, AVG, etc.) for the requested visualization, "
    "(3) execute it with run_query, (4) call plot_chart with the results — do NOT display_table the query result either. "
    "Use select_data only for raw row previews, not for chart data. "
    "When the user asks to find or list tables by name pattern (e.g. 'tables with X in the name'), "
    "use search_tables — never iterate show_tables across schemas; search_tables covers the whole catalog at once. "
    "Delegate multi-step work to run_task so only the summary reaches this context: "
    "use run_task for chart building, ER diagrams, schema exploration spanning multiple tables, "
    "and any task that needs 3 or more tool calls. "
    "Simple single lookups (show_catalogs, show_schemas, show_tables, list_warehouses) can be called directly. "
    "When delegating to run_task: always use the exact catalog.schema.table names already established "
    "in this conversation — never ask the subagent to discover them from scratch. "
    "If a previous turn identified bakehouse.sales.sales_transactions, write that full name in the task. "
    "Never re-search for objects the conversation has already found. "
    "Call render_er_diagram only when the user explicitly asks for a diagram or ER diagram; "
    "never call it if you have already delegated the diagram work to run_task — the subagent handles it. "
    "For ER diagrams: call describe_table on EVERY table to be included, then call render_er_diagram. "
    "Include ALL tables that belong to the schema — never drop tables to save space. "
    "Include all columns for each entity — Python will automatically keep only key columns. "
    "Infer FK relationships from those columns; use 'one_to_many' for nullable FKs. "
    "NEVER output or echo Mermaid code as text — always use render_er_diagram; "
    "after calling it write only one brief sentence. "
    "Wrap SQL in ```sql code blocks."
)


_MERMAID_FENCE_RE = re.compile(r'```mermaid\s*\n(.*?)```', re.DOTALL | re.IGNORECASE)
_MERMAID_BARE_RE = re.compile(r'(%%\{init[^%]*\}%%\s*)?(erDiagram\b)', re.IGNORECASE)


def _hoist_mermaid(content: str, ui_elements: list) -> str:
    """If the LLM wrote raw Mermaid code as text instead of calling render_er_diagram,
    extract it into ui_elements and strip it from the displayed content."""
    m = _MERMAID_FENCE_RE.search(content)
    if m:
        code = m.group(1).strip()
        if code and re.search(r'erDiagram', code, re.IGNORECASE):
            if not any(e.get("type") == "diagram" for e in ui_elements):
                ui_elements.append({"type": "diagram", "mermaid_code": code, "title": ""})
            return (content[:m.start()] + content[m.end():]).strip()
    m = _MERMAID_BARE_RE.search(content)
    if m:
        code = content[m.start():].strip()
        if not any(e.get("type") == "diagram" for e in ui_elements):
            ui_elements.append({"type": "diagram", "mermaid_code": code, "title": ""})
        return content[:m.start()].strip()
    return content


_TRIM_THRESHOLD_CHARS = 100_000 * 4  # ≈ 100 k tokens × 4 chars/token
_TRIM_KEEP_LAST = 20                  # always keep the most recent N messages


def trim_context(messages: list) -> list:
    """Summarize and drop old messages if the history exceeds the token budget.

    Calls the LLM once to generate a summary only when trimming is needed.
    Returns messages unchanged on any failure.
    """
    if sum(len(json.dumps(m)) for m in messages) <= _TRIM_THRESHOLD_CHARS:
        return messages
    if len(messages) <= _TRIM_KEEP_LAST:
        return messages

    old, recent = messages[:-_TRIM_KEEP_LAST], messages[-_TRIM_KEEP_LAST:]
    conversation = "\n".join(
        f"{m['role'].upper()}: {m['content']}"
        for m in old
        if m.get("content")
    )
    try:
        client = get_client()
        resp = client.predict(
            endpoint=MODEL,
            inputs={"messages": [{
                "role": "user",
                "content": (
                    "Summarize this Databricks assistant conversation. "
                    "Capture: what was explored, key objects found "
                    "(catalogs/schemas/tables), SQL results, and context "
                    "needed to continue the work.\n\n" + conversation
                ),
            }]},
        )
        summary = resp["choices"][0]["message"]["content"]
    except Exception:
        return messages

    return [
        {"role": "user", "content": f"[Earlier conversation summary] {summary}"},
    ] + recent


def get_client():
    return get_deploy_client("databricks")


_MAX_RETRIES = 1

_RUN_TASK_DEFINITION = {
    "type": "function",
    "function": {
        "name": "run_task",
        "description": (
            "Delegate a multi-step data task to a subagent. "
            "The subagent runs all needed tool calls internally; only its final text summary "
            "reaches this context, keeping it clean. "
            "Any tables, charts, or diagrams it produces surface automatically in the UI. "
            "Use for: chart building, ER diagrams, schema exploration spanning multiple tables, "
            "and any task requiring 3 or more tool calls. "
            "CRITICAL: the subagent has NO conversation history. "
            "Always include the exact fully-qualified names (catalog.schema.table) from the current "
            "conversation — never let the subagent discover them from scratch."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "task": {
                    "type": "string",
                    "description": (
                        "Self-contained instruction. MUST include the exact catalog.schema.table "
                        "names already identified in this conversation — do not write vague names "
                        "like 'sales_transactions'; write 'bakehouse.sales.sales_transactions'. "
                        "Include the user's exact request and any relevant filters or context."
                    ),
                },
                "warehouse_id": {
                    "type": "string",
                    "description": "SQL warehouse ID to use. Pass the active warehouse_id.",
                },
            },
            "required": ["task", "warehouse_id"],
        },
    },
}

MAIN_TOOL_DEFINITIONS = TOOL_DEFINITIONS + [_RUN_TASK_DEFINITION]


def _predict(client, full_messages: list, tools: list) -> dict:
    for attempt in range(_MAX_RETRIES + 1):
        try:
            return client.predict(
                endpoint=MODEL,
                inputs={
                    "messages": full_messages,
                    "tools": tools,
                    "tool_choice": "auto",
                },
            )
        except Exception as e:
            if attempt < _MAX_RETRIES and "400" in str(e):
                time.sleep(1)
                continue
            raise RuntimeError(
                "The model returned an unexpected response. "
                "Please try rephrasing your request or try again."
            ) from e


def run_agentic_loop(
    messages: list,
    on_tool_call=None,
    warehouse_id: str | None = None,
    _tool_cache: dict | None = None,
    _is_subagent: bool = False,
) -> tuple[str, list]:
    """Return (content, ui_elements) where ui_elements is an ordered list of
    {"type": "table"|"chart"|"diagram", ...} dicts to render after the text."""
    client = get_client()
    tools = TOOL_DEFINITIONS if _is_subagent else MAIN_TOOL_DEFINITIONS
    system_content = SYSTEM_PROMPT
    if warehouse_id:
        system_content += f" Active SQL warehouse: {warehouse_id}. Use it for all SQL calls."
    full_messages = [{"role": "system", "content": system_content}] + [
        {"role": m["role"], "content": m["content"]} for m in messages
    ]
    ui_elements = []

    while True:
        response = _predict(client, full_messages, tools)
        choice = response["choices"][0]
        message = choice["message"]
        finish_reason = choice.get("finish_reason")

        if finish_reason == "tool_calls":
            full_messages.append(message)
            for tool_call in message.get("tool_calls", []):
                name = tool_call["function"]["name"]
                args = json.loads(tool_call["function"]["arguments"])
                if name == "run_task":
                    if on_tool_call:
                        on_tool_call("run_task", args)
                    sub_cb = (lambda n, a: on_tool_call("↳ " + n, a)) if on_tool_call else None
                    sub_content, sub_ui = run_agentic_loop(
                        messages=[{"role": "user", "content": args["task"]}],
                        warehouse_id=args.get("warehouse_id") or warehouse_id,
                        on_tool_call=sub_cb,
                        _tool_cache=_tool_cache,
                        _is_subagent=True,
                    )
                    ui_elements.extend(sub_ui)
                    result = sub_content or "Task completed."
                elif name == "list_warehouses":
                    if on_tool_call:
                        on_tool_call(name, args)
                    if _tool_cache is not None and "list_warehouses" in _tool_cache:
                        result = _tool_cache["list_warehouses"]
                    else:
                        try:
                            result = execute_tool(name, args)
                        except Exception as e:
                            result = f"Error: {e}"
                        if _tool_cache is not None and not str(result).startswith("Error"):
                            _tool_cache["list_warehouses"] = result
                else:
                    if on_tool_call:
                        on_tool_call(name, args)
                    try:
                        result = execute_tool(name, args)
                    except Exception as e:
                        result = f"Error: {e}"
                if result.startswith(TABLE_SENTINEL):
                    ui_elements.append({"type": "table", "data": json.loads(result[len(TABLE_SENTINEL):])})
                    result = "The table has been sent to the UI for display."
                elif result.startswith(CHART_SENTINEL):
                    chart_elem = {"type": "chart", **json.loads(result[len(CHART_SENTINEL):])}
                    # Drop a preceding display_table whose columns exactly match the chart data —
                    # the LLM often calls both; the chart makes the table redundant.
                    if (ui_elements and ui_elements[-1]["type"] == "table"
                            and ui_elements[-1]["data"] and chart_elem.get("data")
                            and set(ui_elements[-1]["data"][0].keys()) == set(chart_elem["data"][0].keys())):
                        ui_elements.pop()
                    ui_elements.append(chart_elem)
                    result = "The chart has been sent to the UI for display."
                elif result.startswith(DIAGRAM_SENTINEL):
                    ui_elements.append({"type": "diagram", **json.loads(result[len(DIAGRAM_SENTINEL):])})
                    result = "The diagram has been sent to the UI for display."
                full_messages.append({
                    "role": "tool",
                    "tool_call_id": tool_call["id"],
                    "content": result,
                })
        else:
            # At most one diagram per response — keep the first, drop the rest
            diagram_seen = False
            deduped: list = []
            for elem in ui_elements:
                if elem["type"] == "diagram":
                    if diagram_seen:
                        continue
                    diagram_seen = True
                deduped.append(elem)
            content = _hoist_mermaid(message.get("content") or "", deduped)
            return content, deduped


def stream_response(content: str):
    for word in content.split():
        yield word + " "
        time.sleep(0.02)
