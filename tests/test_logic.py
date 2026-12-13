import sys
import os
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "chatbot"))

from logic import stream_llm_response, MODEL, SYSTEM_PROMPT


def make_chunk(content):
    return {"choices": [{"delta": {"content": content}}]}


def run_stream(messages, chunks):
    mock_client = MagicMock()
    mock_client.predict_stream.return_value = iter(chunks)
    with patch("logic.get_client", return_value=mock_client):
        return list(stream_llm_response(messages))


def test_yields_text_chunks():
    tokens = run_stream(
        [{"role": "user", "content": "hi"}],
        [make_chunk("Hello"), make_chunk(" world")],
    )
    assert tokens == ["Hello", " world"]


def test_skips_none_content_chunks():
    tokens = run_stream(
        [{"role": "user", "content": "hi"}],
        [make_chunk(None), make_chunk("ok"), make_chunk(None)],
    )
    assert tokens == ["ok"]


def test_empty_stream_yields_nothing():
    tokens = run_stream([{"role": "user", "content": "hi"}], [])
    assert tokens == []


def test_passes_messages_to_api():
    messages = [{"role": "user", "content": "hello"}]
    mock_client = MagicMock()
    mock_client.predict_stream.return_value = iter([])
    with patch("logic.get_client", return_value=mock_client):
        list(stream_llm_response(messages))
    expected = [{"role": "system", "content": SYSTEM_PROMPT}] + messages
    mock_client.predict_stream.assert_called_once_with(
        endpoint=MODEL,
        inputs={"messages": expected},
    )


def test_uses_correct_model():
    assert MODEL == "databricks-meta-llama-3-3-70b-instruct"


def test_system_prompt_prepended_to_messages():
    messages = [{"role": "user", "content": "hello"}]
    mock_client = MagicMock()
    mock_client.predict_stream.return_value = iter([])
    with patch("logic.get_client", return_value=mock_client):
        list(stream_llm_response(messages))
    sent = mock_client.predict_stream.call_args[1]["inputs"]["messages"]
    assert sent[0] == {"role": "system", "content": SYSTEM_PROMPT}
    assert sent[1:] == messages


def test_system_prompt_not_empty():
    assert SYSTEM_PROMPT and len(SYSTEM_PROMPT) > 20


def test_get_client_uses_databricks_target():
    with patch("logic.get_deploy_client") as mock:
        from logic import get_client
        get_client()
    mock.assert_called_once_with("databricks")
