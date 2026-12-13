import sys
import os
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "chatbot"))

from logic import stream_llm_response, MODEL, SYSTEM_PROMPT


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


def run(messages, side_effects):
    mock_client = MagicMock()
    mock_client.predict.side_effect = side_effects
    with patch("logic.get_client", return_value=mock_client):
        with patch("logic.time.sleep"):
            with patch("logic.execute_tool", return_value="tool_result"):
                return list(stream_llm_response(messages)), mock_client


def test_streams_final_text_word_by_word():
    tokens, _ = run(
        [{"role": "user", "content": "hi"}],
        [_response("Hello world")],
    )
    assert "".join(tokens).strip() == "Hello world"


def test_empty_content_yields_nothing():
    tokens, _ = run(
        [{"role": "user", "content": "hi"}],
        [_response("")],
    )
    assert tokens == []


def test_system_prompt_prepended():
    messages = [{"role": "user", "content": "hello"}]
    _, mock_client = run(messages, [_response("ok")])
    sent = mock_client.predict.call_args[1]["inputs"]["messages"]
    assert sent[0] == {"role": "system", "content": SYSTEM_PROMPT}
    assert sent[1:] == messages


def test_tools_passed_to_predict():
    from logic import TOOL_DEFINITIONS
    _, mock_client = run(
        [{"role": "user", "content": "hi"}],
        [_response("ok")],
    )
    inputs = mock_client.predict.call_args[1]["inputs"]
    assert inputs["tools"] == TOOL_DEFINITIONS
    assert inputs["tool_choice"] == "auto"


def test_tool_call_executes_and_loops():
    tool_call = {
        "id": "call_1",
        "type": "function",
        "function": {"name": "show_catalogs", "arguments": "{}"},
    }
    mock_client = MagicMock()
    mock_client.predict.side_effect = [
        _tool_call_response([tool_call]),
        _response("Here are the catalogs"),
    ]
    with patch("logic.get_client", return_value=mock_client):
        with patch("logic.time.sleep"):
            with patch("logic.execute_tool", return_value="[catalogs]") as mock_tool:
                tokens = list(stream_llm_response([{"role": "user", "content": "show catalogs"}]))

    mock_tool.assert_called_once_with("show_catalogs", {})
    assert mock_client.predict.call_count == 2
    assert "".join(tokens).strip() == "Here are the catalogs"


def test_tool_call_result_appended_to_messages():
    tool_call = {
        "id": "call_42",
        "type": "function",
        "function": {"name": "show_schemas", "arguments": '{"catalog": "main"}'},
    }
    mock_client = MagicMock()
    mock_client.predict.side_effect = [
        _tool_call_response([tool_call]),
        _response("Done"),
    ]
    with patch("logic.get_client", return_value=mock_client):
        with patch("logic.time.sleep"):
            with patch("logic.execute_tool", return_value="schema_data"):
                list(stream_llm_response([{"role": "user", "content": "hi"}]))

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
        with patch("logic.time.sleep"):
            list(stream_llm_response([{"role": "user", "content": "hi"}]))

    second_call_messages = mock_client.predict.call_args_list[1][1]["inputs"]["messages"]
    tool_result = next(m for m in second_call_messages if m.get("role") == "tool")
    assert "Error" in tool_result["content"]


def test_uses_correct_model():
    assert MODEL == "databricks-meta-llama-3-3-70b-instruct"


def test_system_prompt_not_empty():
    assert SYSTEM_PROMPT and len(SYSTEM_PROMPT) > 20


def test_get_client_uses_databricks_target():
    with patch("logic.get_deploy_client") as mock:
        from logic import get_client
        get_client()
    mock.assert_called_once_with("databricks")
