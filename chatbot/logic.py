import json
import time

from mlflow.deployments import get_deploy_client

from tools import TOOL_DEFINITIONS, TABLE_SENTINEL, CHART_SENTINEL, execute_tool

MODEL = "databricks-meta-llama-3-3-70b-instruct"

SYSTEM_PROMPT = (
    "You are a Databricks assistant. You help users interact with Databricks objects: "
    "describing, selecting, and manipulating catalogs, schemas, tables, clusters, jobs, "
    "notebooks, and other Databricks resources. Be concise and precise. "
    "When referencing Databricks objects, use their full qualified names where relevant. "
    "Before executing any SQL tool for the first time in a conversation, call list_warehouses "
    "to discover available warehouses and pick the most appropriate running one. "
    "Remember the warehouse ID and reuse it for all subsequent SQL tool calls in this conversation. "
    "Format all responses using Markdown. "
    "Whenever you have a list of objects or rows to show (results from select_data, "
    "show_schemas, show_tables, show_catalogs, describe_table, list_warehouses, or any "
    "structured data), you MUST call display_table with the raw JSON first. "
    "Your text response must then contain only a single brief sentence summarising what "
    "was found (e.g. 'Found 15 schemas in catalog samples.' or 'Here are the results:'). "
    "Never enumerate or list individual items in your text — the table handles all data display. "
    "Use plot_chart ONLY when the user explicitly asks to visualize, plot, draw a graph, or create a chart — never call it automatically for data results. "
    "Wrap all SQL statements in fenced code blocks with the 'sql' language tag. "
    "Use bold headers to separate distinct sections in longer responses."
)


def get_client():
    return get_deploy_client("databricks")


def run_agentic_loop(messages: list) -> tuple[str, list, list]:
    client = get_client()
    full_messages = [{"role": "system", "content": SYSTEM_PROMPT}] + list(messages)
    tables = []
    charts = []

    while True:
        response = client.predict(
            endpoint=MODEL,
            inputs={
                "messages": full_messages,
                "tools": TOOL_DEFINITIONS,
                "tool_choice": "auto",
            },
        )
        choice = response["choices"][0]
        message = choice["message"]
        finish_reason = choice.get("finish_reason")

        if finish_reason == "tool_calls":
            full_messages.append(message)
            for tool_call in message.get("tool_calls", []):
                name = tool_call["function"]["name"]
                args = json.loads(tool_call["function"]["arguments"])
                try:
                    result = execute_tool(name, args)
                except ValueError as e:
                    result = f"Error: {e}"
                if result.startswith(TABLE_SENTINEL):
                    tables.append(json.loads(result[len(TABLE_SENTINEL):]))
                    result = "The table has been sent to the UI for display."
                elif result.startswith(CHART_SENTINEL):
                    charts.append(json.loads(result[len(CHART_SENTINEL):]))
                    result = "The chart has been sent to the UI for display."
                full_messages.append({
                    "role": "tool",
                    "tool_call_id": tool_call["id"],
                    "content": result,
                })
        else:
            return message.get("content") or "", tables, charts


def stream_response(content: str):
    for word in content.split():
        yield word + " "
        time.sleep(0.02)
