import sys
import os
import json
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "chatbot"))

from logic import run_agentic_loop, stream_response, MODEL, SYSTEM_PROMPT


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
            content, tables, charts = run_agentic_loop(messages)
    return content, tables, charts, mock_client


# --- run_agentic_loop: basic ---

def test_returns_final_content():
    content, tables, charts, _ = run_loop(
        [{"role": "user", "content": "hi"}],
        [_response("Hello world")],
    )
    assert content == "Hello world"
    assert tables == []
    assert charts == []


def test_empty_content_returns_empty_string():
    content, tables, charts, _ = run_loop(
        [{"role": "user", "content": "hi"}],
        [_response("")],
    )
    assert content == ""
    assert tables == []
    assert charts == []


def test_system_prompt_prepended():
    messages = [{"role": "user", "content": "hello"}]
    _, _, _, mock_client = run_loop(messages, [_response("ok")])
    sent = mock_client.predict.call_args[1]["inputs"]["messages"]
    assert sent[0] == {"role": "system", "content": SYSTEM_PROMPT}
    assert sent[1:] == messages


def test_tools_passed_to_predict():
    from logic import TOOL_DEFINITIONS
    _, _, _, mock_client = run_loop(
        [{"role": "user", "content": "hi"}],
        [_response("ok")],
    )
    inputs = mock_client.predict.call_args[1]["inputs"]
    assert inputs["tools"] == TOOL_DEFINITIONS
    assert inputs["tool_choice"] == "auto"


# --- run_agentic_loop: tool call loop ---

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
            content, tables, charts = run_agentic_loop([{"role": "user", "content": "show catalogs"}])

    mock_tool.assert_called_once_with("show_catalogs", {"warehouse_id": "wh-1"})
    assert mock_client.predict.call_count == 2
    assert content == "Here are the catalogs"
    assert tables == []
    assert charts == []


def test_tool_call_result_appended_to_messages():
    tool_call = {
        "id": "call_42",
        "type": "function",
        "function": {"name": "show_schemas", "arguments": '{"catalog": "main", "warehouse_id": "wh-1"}'},
    }
    mock_client = MagicMock()
    mock_client.predict.side_effect = [
        _tool_call_response([tool_call]),
        _response("Done"),
    ]
    with patch("logic.get_client", return_value=mock_client):
        with patch("logic.execute_tool", return_value="schema_data"):
            run_agentic_loop([{"role": "user", "content": "hi"}])  # noqa: F841

    second_call_messages = mock_client.predict.call_args_list[1][1]["inputs"]["messages"]
    tool_result = next(m for m in second_call_messages if m.get("role") == "tool")
    assert tool_result["tool_call_id"] == "call_42"
    assert tool_result["content"] == "schema_data"


def test_tool_validation_error_returned_as_message():
    tool_call = {
        "id": "call_bad",
        "type": "function",
        "function": {"name": "show_schemas", "arguments": '{"catalog": "bad; DROP TABLE", "warehouse_id": "wh-1"}'},
    }
    mock_client = MagicMock()
    mock_client.predict.side_effect = [
        _tool_call_response([tool_call]),
        _response("Done"),
    ]
    with patch("logic.get_client", return_value=mock_client):
        run_agentic_loop([{"role": "user", "content": "hi"}])

    second_call_messages = mock_client.predict.call_args_list[1][1]["inputs"]["messages"]
    tool_result = next(m for m in second_call_messages if m.get("role") == "tool")
    assert "Error" in tool_result["content"]


# --- run_agentic_loop: display_table ---

def test_display_table_result_collected_as_table():
    rows = [{"id": 1, "name": "Alice"}, {"id": 2, "name": "Bob"}]
    sentinel_result = f"__TABLE__:{json.dumps(rows)}"
    tool_call = {
        "id": "call_dt",
        "type": "function",
        "function": {"name": "display_table", "arguments": json.dumps({"data_json": json.dumps(rows)})},
    }
    mock_client = MagicMock()
    mock_client.predict.side_effect = [
        _tool_call_response([tool_call]),
        _response("Here is the data."),
    ]
    with patch("logic.get_client", return_value=mock_client):
        with patch("logic.execute_tool", return_value=sentinel_result):
            content, tables, charts = run_agentic_loop([{"role": "user", "content": "show data"}])

    assert tables == [rows]
    assert charts == []
    assert content == "Here is the data."


def test_display_table_sends_placeholder_to_llm():
    rows = [{"x": 1}]
    sentinel_result = f"__TABLE__:{json.dumps(rows)}"
    tool_call = {
        "id": "call_dt",
        "type": "function",
        "function": {"name": "display_table", "arguments": json.dumps({"data_json": json.dumps(rows)})},
    }
    mock_client = MagicMock()
    mock_client.predict.side_effect = [
        _tool_call_response([tool_call]),
        _response("Done"),
    ]
    with patch("logic.get_client", return_value=mock_client):
        with patch("logic.execute_tool", return_value=sentinel_result):
            run_agentic_loop([{"role": "user", "content": "hi"}])

    second_messages = mock_client.predict.call_args_list[1][1]["inputs"]["messages"]
    tool_result = next(m for m in second_messages if m.get("role") == "tool")
    assert "display" in tool_result["content"].lower()
    assert "__TABLE__" not in tool_result["content"]


def test_chart_result_collected():
    payload = {"data": [{"x": 1, "y": 2}], "chart_type": "bar", "x_column": "x", "y_columns": ["y"], "title": ""}
    sentinel_result = f"__CHART__:{json.dumps(payload)}"
    tool_call = {
        "id": "call_ch",
        "type": "function",
        "function": {"name": "plot_chart", "arguments": json.dumps({"data_json": "[]", "chart_type": "bar", "x_column": "x", "y_columns": ["y"]})},
    }
    mock_client = MagicMock()
    mock_client.predict.side_effect = [
        _tool_call_response([tool_call]),
        _response("Here is the chart."),
    ]
    with patch("logic.get_client", return_value=mock_client):
        with patch("logic.execute_tool", return_value=sentinel_result):
            content, tables, charts = run_agentic_loop([{"role": "user", "content": "plot it"}])

    assert charts == [payload]
    assert tables == []
    assert content == "Here is the chart."


def test_chart_sends_placeholder_to_llm():
    payload = {"data": [], "chart_type": "line", "x_column": "x", "y_columns": ["y"], "title": ""}
    sentinel_result = f"__CHART__:{json.dumps(payload)}"
    tool_call = {
        "id": "call_ch2",
        "type": "function",
        "function": {"name": "plot_chart", "arguments": json.dumps({"data_json": "[]", "chart_type": "line", "x_column": "x", "y_columns": ["y"]})},
    }
    mock_client = MagicMock()
    mock_client.predict.side_effect = [
        _tool_call_response([tool_call]),
        _response("Done"),
    ]
    with patch("logic.get_client", return_value=mock_client):
        with patch("logic.execute_tool", return_value=sentinel_result):
            run_agentic_loop([{"role": "user", "content": "hi"}])

    second_messages = mock_client.predict.call_args_list[1][1]["inputs"]["messages"]
    tool_result = next(m for m in second_messages if m.get("role") == "tool")
    assert "chart" in tool_result["content"].lower()
    assert "__CHART__" not in tool_result["content"]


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
