import sys
import os
import json
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "chatbot"))

from logic import (run_agentic_loop, stream_response, MODEL, SYSTEM_PROMPT, _hoist_mermaid,
                   trim_context, _TRIM_THRESHOLD_CHARS, _TRIM_KEEP_LAST)


def _response(content, finish_reason="stop", tool_calls=None):
    return {
        "choices": [{
            "message": {"role": "assistant", "content": content, "tool_calls": tool_calls},
            "finish_reason": finish_reason,
        }]
    }


def _tool_call_response(tool_calls):
    return {
        "choices": [{
            "message": {"role": "assistant", "content": None, "tool_calls": tool_calls},
            "finish_reason": "tool_calls",
        }]
    }


def run_loop(messages, side_effects, tool_return="tool_result"):
    mock_client = MagicMock()
    mock_client.predict.side_effect = side_effects
    with patch("logic.get_client", return_value=mock_client):
        with patch("logic.execute_tool", return_value=tool_return):
            content, ui_elements = run_agentic_loop(messages)
    return content, ui_elements, mock_client


# --- basic ---

def test_returns_final_content():
    content, ui, _ = run_loop([{"role": "user", "content": "hi"}], [_response("Hello world")])
    assert content == "Hello world"
    assert ui == []


def test_empty_content_returns_empty_string():
    content, ui, _ = run_loop([{"role": "user", "content": "hi"}], [_response("")])
    assert content == ""
    assert ui == []


def test_system_prompt_prepended():
    messages = [{"role": "user", "content": "hello"}]
    _, _, mock_client = run_loop(messages, [_response("ok")])
    sent = mock_client.predict.call_args[1]["inputs"]["messages"]
    assert sent[0]["role"] == "system"
    assert sent[0]["content"].startswith(SYSTEM_PROMPT)
    assert sent[1:] == messages


def test_tools_passed_to_predict():
    from logic import MAIN_TOOL_DEFINITIONS
    _, _, mock_client = run_loop([{"role": "user", "content": "hi"}], [_response("ok")])
    inputs = mock_client.predict.call_args[1]["inputs"]
    assert inputs["tools"] == MAIN_TOOL_DEFINITIONS
    assert inputs["tool_choice"] == "auto"


# --- tool call loop ---

def test_tool_call_executes_and_loops():
    tool_call = {
        "id": "call_1",
        "type": "function",
        "function": {"name": "show_catalogs", "arguments": '{"warehouse_id": "wh-1"}'},
    }
    mock_client = MagicMock()
    mock_client.predict.side_effect = [
        _tool_call_response([tool_call]),
        _response("Here are the catalogs"),
    ]
    with patch("logic.get_client", return_value=mock_client):
        with patch("logic.execute_tool", return_value="[catalogs]") as mock_tool:
            content, ui = run_agentic_loop([{"role": "user", "content": "show catalogs"}])

    mock_tool.assert_called_once_with("show_catalogs", {"warehouse_id": "wh-1"})
    assert mock_client.predict.call_count == 2
    assert content == "Here are the catalogs"
    assert ui == []


def test_tool_call_result_appended_to_messages():
    tool_call = {
        "id": "call_42",
        "type": "function",
        "function": {"name": "show_schemas", "arguments": '{"catalog": "main", "warehouse_id": "wh-1"}'},
    }
    mock_client = MagicMock()
    mock_client.predict.side_effect = [_tool_call_response([tool_call]), _response("Done")]
    with patch("logic.get_client", return_value=mock_client):
        with patch("logic.execute_tool", return_value="schema_data"):
            run_agentic_loop([{"role": "user", "content": "hi"}])
    second_messages = mock_client.predict.call_args_list[1][1]["inputs"]["messages"]
    tool_result = next(m for m in second_messages if m.get("role") == "tool")
    assert tool_result["tool_call_id"] == "call_42"
    assert tool_result["content"] == "schema_data"


def test_tool_validation_error_returned_as_message():
    tool_call = {
        "id": "call_bad",
        "type": "function",
        "function": {"name": "show_schemas", "arguments": '{"catalog": "bad; DROP TABLE", "warehouse_id": "wh-1"}'},
    }
    mock_client = MagicMock()
    mock_client.predict.side_effect = [_tool_call_response([tool_call]), _response("Done")]
    with patch("logic.get_client", return_value=mock_client):
        run_agentic_loop([{"role": "user", "content": "hi"}])
    second_messages = mock_client.predict.call_args_list[1][1]["inputs"]["messages"]
    tool_result = next(m for m in second_messages if m.get("role") == "tool")
    assert "Error" in tool_result["content"]


# --- ui_elements: table ---

def test_table_collected_as_ui_element():
    rows = [{"id": 1, "name": "Alice"}]
    sentinel = f"__TABLE__:{json.dumps(rows)}"
    tool_call = {"id": "c1", "type": "function", "function": {"name": "display_table", "arguments": "{}"}}
    mock_client = MagicMock()
    mock_client.predict.side_effect = [_tool_call_response([tool_call]), _response("Done.")]
    with patch("logic.get_client", return_value=mock_client):
        with patch("logic.execute_tool", return_value=sentinel):
            content, ui = run_agentic_loop([{"role": "user", "content": "show"}])
    assert ui == [{"type": "table", "data": rows}]


def test_table_placeholder_sent_to_llm():
    rows = [{"x": 1}]
    sentinel = f"__TABLE__:{json.dumps(rows)}"
    tool_call = {"id": "c1", "type": "function", "function": {"name": "display_table", "arguments": "{}"}}
    mock_client = MagicMock()
    mock_client.predict.side_effect = [_tool_call_response([tool_call]), _response("Done")]
    with patch("logic.get_client", return_value=mock_client):
        with patch("logic.execute_tool", return_value=sentinel):
            run_agentic_loop([{"role": "user", "content": "hi"}])
    second_messages = mock_client.predict.call_args_list[1][1]["inputs"]["messages"]
    tool_result = next(m for m in second_messages if m.get("role") == "tool")
    assert "__TABLE__" not in tool_result["content"]


# --- ui_elements: chart ---

def test_chart_collected_as_ui_element():
    payload = {"data": [{"x": 1, "y": 2}], "chart_type": "bar", "x_column": "x", "y_columns": ["y"], "title": ""}
    sentinel = f"__CHART__:{json.dumps(payload)}"
    tool_call = {"id": "c2", "type": "function", "function": {"name": "plot_chart", "arguments": "{}"}}
    mock_client = MagicMock()
    mock_client.predict.side_effect = [_tool_call_response([tool_call]), _response("Chart done.")]
    with patch("logic.get_client", return_value=mock_client):
        with patch("logic.execute_tool", return_value=sentinel):
            content, ui = run_agentic_loop([{"role": "user", "content": "plot"}])
    assert ui == [{"type": "chart", **payload}]


def test_chart_placeholder_sent_to_llm():
    payload = {"data": [], "chart_type": "line", "x_column": "x", "y_columns": ["y"], "title": ""}
    sentinel = f"__CHART__:{json.dumps(payload)}"
    tool_call = {"id": "c2", "type": "function", "function": {"name": "plot_chart", "arguments": "{}"}}
    mock_client = MagicMock()
    mock_client.predict.side_effect = [_tool_call_response([tool_call]), _response("Done")]
    with patch("logic.get_client", return_value=mock_client):
        with patch("logic.execute_tool", return_value=sentinel):
            run_agentic_loop([{"role": "user", "content": "hi"}])
    second_messages = mock_client.predict.call_args_list[1][1]["inputs"]["messages"]
    tool_result = next(m for m in second_messages if m.get("role") == "tool")
    assert "__CHART__" not in tool_result["content"]


# --- ui_elements: diagram ---

def test_diagram_collected_as_ui_element():
    mermaid = "erDiagram\n  CUSTOMER ||--o{ ORDER : places"
    payload = {"mermaid_code": mermaid, "title": "Schema"}
    sentinel = f"__DIAGRAM__:{json.dumps(payload)}"
    tool_call = {"id": "c3", "type": "function", "function": {"name": "render_diagram", "arguments": "{}"}}
    mock_client = MagicMock()
    mock_client.predict.side_effect = [_tool_call_response([tool_call]), _response("ER diagram ready.")]
    with patch("logic.get_client", return_value=mock_client):
        with patch("logic.execute_tool", return_value=sentinel):
            content, ui = run_agentic_loop([{"role": "user", "content": "draw ER"}])
    assert ui == [{"type": "diagram", **payload}]
    assert content == "ER diagram ready."


def test_diagram_placeholder_sent_to_llm():
    payload = {"mermaid_code": "erDiagram\n  A ||--o{ B : has", "title": ""}
    sentinel = f"__DIAGRAM__:{json.dumps(payload)}"
    tool_call = {"id": "c3", "type": "function", "function": {"name": "render_diagram", "arguments": "{}"}}
    mock_client = MagicMock()
    mock_client.predict.side_effect = [_tool_call_response([tool_call]), _response("Done")]
    with patch("logic.get_client", return_value=mock_client):
        with patch("logic.execute_tool", return_value=sentinel):
            run_agentic_loop([{"role": "user", "content": "hi"}])
    second_messages = mock_client.predict.call_args_list[1][1]["inputs"]["messages"]
    tool_result = next(m for m in second_messages if m.get("role") == "tool")
    assert "__DIAGRAM__" not in tool_result["content"]
    assert "diagram" in tool_result["content"].lower()


# --- diagram deduplication ---

def test_duplicate_diagrams_are_deduplicated():
    mermaid = "erDiagram\n  A ||--o{ B : has"
    payload = {"mermaid_code": mermaid, "title": ""}
    sentinel = f"__DIAGRAM__:{json.dumps(payload)}"
    call1 = {"id": "d1", "type": "function", "function": {"name": "render_diagram", "arguments": "{}"}}
    call2 = {"id": "d2", "type": "function", "function": {"name": "render_diagram", "arguments": "{}"}}
    mock_client = MagicMock()
    mock_client.predict.side_effect = [_tool_call_response([call1, call2]), _response("Done.")]
    with patch("logic.get_client", return_value=mock_client):
        with patch("logic.execute_tool", return_value=sentinel):
            _, ui = run_agentic_loop([{"role": "user", "content": "draw ER"}])
    assert len([e for e in ui if e["type"] == "diagram"]) == 1


# --- on_tool_call callback ---

def test_on_tool_call_callback_invoked():
    tool_call = {
        "id": "c1", "type": "function",
        "function": {"name": "show_catalogs", "arguments": '{"warehouse_id": "wh-1"}'},
    }
    called = []
    mock_client = MagicMock()
    mock_client.predict.side_effect = [_tool_call_response([tool_call]), _response("Done")]
    with patch("logic.get_client", return_value=mock_client):
        with patch("logic.execute_tool", return_value="result"):
            run_agentic_loop(
                [{"role": "user", "content": "hi"}],
                on_tool_call=lambda n, a: called.append((n, a)),
            )
    assert len(called) == 1
    assert called[0][0] == "show_catalogs"


def test_warehouse_id_injected_into_system_prompt():
    mock_client = MagicMock()
    mock_client.predict.side_effect = [_response("ok")]
    with patch("logic.get_client", return_value=mock_client):
        run_agentic_loop(
            [{"role": "user", "content": "hi"}],
            warehouse_id="wh-cached",
        )
    sent = mock_client.predict.call_args[1]["inputs"]["messages"]
    assert "wh-cached" in sent[0]["content"]


def test_list_warehouses_always_in_tools():
    for wh in (None, "wh-1"):
        mock_client = MagicMock()
        mock_client.predict.side_effect = [_response("ok")]
        with patch("logic.get_client", return_value=mock_client):
            run_agentic_loop([{"role": "user", "content": "hi"}], warehouse_id=wh)
        tools = mock_client.predict.call_args[1]["inputs"]["tools"]
        names = [t["function"]["name"] for t in tools]
        assert "list_warehouses" in names, f"list_warehouses missing when warehouse_id={wh!r}"


def test_list_warehouses_result_is_cached():
    tool_call = {
        "id": "lw1", "type": "function",
        "function": {"name": "list_warehouses", "arguments": "{}"},
    }
    mock_client = MagicMock()
    mock_client.predict.side_effect = [
        _tool_call_response([tool_call]),
        _tool_call_response([tool_call]),
        _response("done"),
    ]
    cache = {}
    with patch("logic.get_client", return_value=mock_client):
        with patch("logic.execute_tool", return_value='[{"id":"wh-1"}]') as mock_tool:
            run_agentic_loop(
                [{"role": "user", "content": "hi"}],
                _tool_cache=cache,
            )
    assert mock_tool.call_count == 1
    assert "list_warehouses" in cache


def test_no_warehouse_id_no_injection():
    mock_client = MagicMock()
    mock_client.predict.side_effect = [_response("ok")]
    with patch("logic.get_client", return_value=mock_client):
        run_agentic_loop([{"role": "user", "content": "hi"}])
    sent = mock_client.predict.call_args[1]["inputs"]["messages"]
    assert "Active SQL warehouse" not in sent[0]["content"]


# --- run_task subagent delegation ---

def test_run_task_delegates_and_returns_summary():
    task_call = {
        "id": "rt1", "type": "function",
        "function": {"name": "run_task", "arguments": json.dumps({"task": "describe tables", "warehouse_id": "wh-1"})},
    }
    mock_client = MagicMock()
    # call order: main→run_task, subagent→final, main→final
    mock_client.predict.side_effect = [
        _tool_call_response([task_call]),
        _response("Tables described."),
        _response("Here are the tables."),
    ]
    with patch("logic.get_client", return_value=mock_client):
        with patch("logic.execute_tool", return_value="result"):
            content, ui = run_agentic_loop([{"role": "user", "content": "describe tables"}])
    assert content == "Here are the tables."
    assert mock_client.predict.call_count == 3


def test_subagent_uses_tool_definitions_not_main():
    task_call = {
        "id": "rt1", "type": "function",
        "function": {"name": "run_task", "arguments": json.dumps({"task": "do something", "warehouse_id": "wh-1"})},
    }
    mock_client = MagicMock()
    mock_client.predict.side_effect = [
        _tool_call_response([task_call]),
        _response("done"),
        _response("ok"),
    ]
    with patch("logic.get_client", return_value=mock_client):
        with patch("logic.execute_tool", return_value="res"):
            run_agentic_loop([{"role": "user", "content": "hi"}])
    calls = mock_client.predict.call_args_list
    main_names = {t["function"]["name"] for t in calls[0][1]["inputs"]["tools"]}
    sub_names  = {t["function"]["name"] for t in calls[1][1]["inputs"]["tools"]}
    # Main: has run_task and list_warehouses
    assert "run_task" in main_names and "list_warehouses" in main_names
    # Subagent: no run_task, but list_warehouses is always available
    assert "run_task" not in sub_names
    assert "list_warehouses" in sub_names


def test_run_task_ui_elements_bubble_up():
    rows = [{"x": 1}]
    table_sentinel = f"__TABLE__:{json.dumps(rows)}"
    table_call = {"id": "tc1", "type": "function", "function": {"name": "display_table", "arguments": "{}"}}
    task_call = {
        "id": "rt1", "type": "function",
        "function": {"name": "run_task", "arguments": json.dumps({"task": "show table", "warehouse_id": "wh-1"})},
    }
    mock_client = MagicMock()
    mock_client.predict.side_effect = [
        _tool_call_response([task_call]),    # main: run_task
        _tool_call_response([table_call]),   # subagent: display_table
        _response("Table shown."),           # subagent: final
        _response("Here is the table."),     # main: final
    ]
    with patch("logic.get_client", return_value=mock_client):
        with patch("logic.execute_tool", return_value=table_sentinel):
            content, ui = run_agentic_loop([{"role": "user", "content": "show table"}])
    assert content == "Here is the table."
    assert len(ui) == 1
    assert ui[0]["type"] == "table"
    assert ui[0]["data"] == rows


# --- trim_context ---

def _make_messages(n: int) -> list:
    return [{"role": "user" if i % 2 == 0 else "assistant", "content": "x" * 100}
            for i in range(n)]


def test_trim_context_no_op_below_threshold():
    msgs = _make_messages(10)
    assert trim_context(msgs) is msgs


def test_trim_context_no_op_too_few_messages():
    big = [{"role": "user", "content": "x" * (_TRIM_THRESHOLD_CHARS + 1)}]
    result = trim_context(big)
    assert result is big


def test_trim_context_summarizes_when_over_threshold():
    msg_size = (_TRIM_THRESHOLD_CHARS // (_TRIM_KEEP_LAST + 5)) + 1
    msgs = [{"role": "user" if i % 2 == 0 else "assistant", "content": "x" * msg_size}
            for i in range(_TRIM_KEEP_LAST + 5)]

    mock_client = MagicMock()
    mock_client.predict.return_value = {
        "choices": [{"message": {"content": "Summary of earlier work."}}]
    }
    with patch("logic.get_client", return_value=mock_client):
        result = trim_context(msgs)

    assert len(result) == _TRIM_KEEP_LAST + 1
    assert result[0]["role"] == "user"
    assert "Summary of earlier work." in result[0]["content"]
    assert result[1:] == msgs[-_TRIM_KEEP_LAST:]


def test_trim_context_returns_unchanged_on_llm_failure():
    msg_size = (_TRIM_THRESHOLD_CHARS // (_TRIM_KEEP_LAST + 5)) + 1
    msgs = [{"role": "user", "content": "x" * msg_size}
            for _ in range(_TRIM_KEEP_LAST + 5)]

    with patch("logic.get_client", side_effect=RuntimeError("fail")):
        result = trim_context(msgs)
    assert result is msgs


# --- chart deduplication of preceding table ---

def test_chart_removes_preceding_table_with_same_columns():
    rows = [{"country": "France", "count": "20"}]
    chart_payload = {"data": rows, "chart_type": "bar", "x_column": "country", "y_columns": ["count"], "title": ""}
    table_sentinel = f"__TABLE__:{json.dumps(rows)}"
    chart_sentinel = f"__CHART__:{json.dumps(chart_payload)}"
    table_call = {"id": "t1", "type": "function", "function": {"name": "display_table", "arguments": "{}"}}
    chart_call = {"id": "c1", "type": "function", "function": {"name": "plot_chart", "arguments": "{}"}}
    mock_client = MagicMock()
    mock_client.predict.side_effect = [
        _tool_call_response([table_call, chart_call]),
        _response("Chart done."),
    ]
    results = iter([table_sentinel, chart_sentinel])
    with patch("logic.get_client", return_value=mock_client):
        with patch("logic.execute_tool", side_effect=lambda n, a: next(results)):
            _, ui = run_agentic_loop([{"role": "user", "content": "plot"}])
    assert len(ui) == 1
    assert ui[0]["type"] == "chart"


def test_chart_keeps_table_with_different_columns():
    table_rows = [{"id": 1, "name": "Alice"}]
    chart_rows = [{"country": "France", "count": "20"}]
    chart_payload = {"data": chart_rows, "chart_type": "bar", "x_column": "country", "y_columns": ["count"], "title": ""}
    table_sentinel = f"__TABLE__:{json.dumps(table_rows)}"
    chart_sentinel = f"__CHART__:{json.dumps(chart_payload)}"
    table_call = {"id": "t1", "type": "function", "function": {"name": "display_table", "arguments": "{}"}}
    chart_call = {"id": "c1", "type": "function", "function": {"name": "plot_chart", "arguments": "{}"}}
    mock_client = MagicMock()
    mock_client.predict.side_effect = [
        _tool_call_response([table_call, chart_call]),
        _response("Done."),
    ]
    results = iter([table_sentinel, chart_sentinel])
    with patch("logic.get_client", return_value=mock_client):
        with patch("logic.execute_tool", side_effect=lambda n, a: next(results)):
            _, ui = run_agentic_loop([{"role": "user", "content": "hi"}])
    assert len(ui) == 2
    assert ui[0]["type"] == "table"
    assert ui[1]["type"] == "chart"


# --- ui_elements: ordering preserved ---

def test_ui_elements_ordered_by_call_sequence():
    table_rows = [{"id": 1, "name": "Alice"}]
    chart_rows = [{"month": "Jan", "sales": 100}]
    chart_payload = {"data": chart_rows, "chart_type": "bar", "x_column": "month", "y_columns": ["sales"], "title": ""}
    table_sentinel = f"__TABLE__:{json.dumps(table_rows)}"
    chart_sentinel = f"__CHART__:{json.dumps(chart_payload)}"
    table_call = {"id": "t1", "type": "function", "function": {"name": "display_table", "arguments": "{}"}}
    chart_call = {"id": "c1", "type": "function", "function": {"name": "plot_chart", "arguments": "{}"}}
    mock_client = MagicMock()
    mock_client.predict.side_effect = [
        _tool_call_response([table_call, chart_call]),
        _response("Done"),
    ]
    results = iter([table_sentinel, chart_sentinel])
    with patch("logic.get_client", return_value=mock_client):
        with patch("logic.execute_tool", side_effect=lambda n, a: next(results)):
            _, ui = run_agentic_loop([{"role": "user", "content": "hi"}])
    assert ui[0]["type"] == "table"
    assert ui[1]["type"] == "chart"


# --- _hoist_mermaid ---

_BARE_MERMAID = "erDiagram\n  CUSTOMER ||--o{ ORDER : places"
_INIT_MERMAID = "%%{init: {'er': {'layoutDirection': 'LR'}}}%%\nerDiagram\n  A ||--o{ B : has"


def test_hoist_mermaid_bare_erdiagram():
    ui = []
    result = _hoist_mermaid("Here is the diagram:\n" + _BARE_MERMAID, ui)
    assert len(ui) == 1 and ui[0]["type"] == "diagram"
    assert "erDiagram" in ui[0]["mermaid_code"]
    assert "erDiagram" not in result


def test_hoist_mermaid_with_init_prefix():
    ui = []
    result = _hoist_mermaid("Done.\n" + _INIT_MERMAID, ui)
    assert len(ui) == 1
    assert ui[0]["mermaid_code"].startswith("%%{init:")
    assert "%%{init:" not in result


def test_hoist_mermaid_inline_no_newline():
    # Reproduces the user's report: everything on one line
    one_liner = "%%{init: {'er': {'layoutDirection': 'LR'}}}%% erDiagram A { int id } A ||--o{ B : has"
    ui = []
    result = _hoist_mermaid(one_liner, ui)
    assert len(ui) == 1
    assert "erDiagram" not in result


def test_hoist_mermaid_fenced_block():
    ui = []
    content = "Sure:\n```mermaid\nerDiagram\n  X ||--o{ Y : ref\n```\nDone."
    result = _hoist_mermaid(content, ui)
    assert len(ui) == 1 and "erDiagram" in ui[0]["mermaid_code"]
    assert "```" not in result


def test_hoist_mermaid_no_duplicate_when_tool_already_called():
    existing_diagram = {"type": "diagram", "mermaid_code": "erDiagram\n  A ||--o{ B : has", "title": ""}
    ui = [existing_diagram]
    _hoist_mermaid("Text\n" + _BARE_MERMAID, ui)
    assert len(ui) == 1  # no second diagram added


def test_hoist_mermaid_strips_text_even_when_tool_called():
    ui = [{"type": "diagram", "mermaid_code": "erDiagram", "title": ""}]
    result = _hoist_mermaid("Here:\n" + _BARE_MERMAID, ui)
    assert "erDiagram" not in result


def test_hoist_mermaid_plain_text_unchanged():
    ui = []
    text = "Here are the schemas: main, hive_metastore"
    assert _hoist_mermaid(text, ui) == text
    assert ui == []


def test_run_agentic_loop_hoists_bare_mermaid():
    mermaid_text = "%%{init: {'er': {}}}%% erDiagram A ||--o{ B : ref"
    content, ui, _ = run_loop(
        [{"role": "user", "content": "draw ER"}],
        [_response(mermaid_text)],
    )
    assert len(ui) == 1 and ui[0]["type"] == "diagram"
    assert "erDiagram" not in content


# --- stream_response ---

def test_stream_response_yields_words():
    with patch("logic.time.sleep"):
        tokens = list(stream_response("Hello world"))
    assert tokens == ["Hello ", "world "]


def test_stream_response_empty_string():
    with patch("logic.time.sleep"):
        tokens = list(stream_response(""))
    assert tokens == []


def test_stream_response_sleeps_per_word():
    with patch("logic.time.sleep") as mock_sleep:
        list(stream_response("one two three"))
    assert mock_sleep.call_count == 3


# --- constants ---

def test_uses_correct_model():
    assert MODEL == "databricks-meta-llama-3-3-70b-instruct"


def test_system_prompt_not_empty():
    assert SYSTEM_PROMPT and len(SYSTEM_PROMPT) > 20


def test_get_client_uses_databricks_target():
    with patch("logic.get_deploy_client") as mock:
        from logic import get_client
        get_client()
    mock.assert_called_once_with("databricks")
