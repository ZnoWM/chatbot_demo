import sys
import os
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "chatbot"))

from logic import stream_llm_response, MODEL


def make_chunk(content):
    chunk = MagicMock()
    chunk.choices[0].delta.content = content
    return chunk


def run_stream(messages, chunks):
    mock_client = MagicMock()
    mock_client.chat.completions.create.return_value = iter(chunks)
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
    mock_client.chat.completions.create.return_value = iter([])
    with patch("logic.get_client", return_value=mock_client):
        list(stream_llm_response(messages))
    mock_client.chat.completions.create.assert_called_once_with(
        model=MODEL,
        messages=messages,
        stream=True,
    )


def test_uses_correct_model():
    assert MODEL == "databricks-meta-llama-3-3-70b-instruct"


def test_get_client_uses_env_vars():
    with patch.dict(os.environ, {"DATABRICKS_TOKEN": "tok", "DATABRICKS_HOST": "https://host"}):
        from logic import get_client
        from openai import OpenAI
        client = get_client()
    assert isinstance(client, OpenAI)
    assert client.api_key == "tok"
    assert "host" in str(client.base_url)
