from types import SimpleNamespace
from unittest.mock import MagicMock

import anthropic
import httpx
import pytest

from src.backend import claude_client


@pytest.fixture(autouse=True)
def reset_client_singleton():
    """claude_client caches its Anthropic client in a module-level global;
    reset it around each test so tests don't leak state into each other."""
    claude_client._client = None
    yield
    claude_client._client = None


def _fake_text_response(text: str, stop_reason: str = "end_turn"):
    """Build an object shaped like anthropic's Message response, just enough
    for _to_reply to work: a list of content blocks with type/text and a stop reason."""
    block = SimpleNamespace(type="text", text=text)
    return SimpleNamespace(content=[block], stop_reason=stop_reason)


def test_get_client_raises_when_api_key_missing(monkeypatch):
    monkeypatch.setattr(claude_client.settings, "anthropic_api_key", "")
    with pytest.raises(RuntimeError, match="ANTHROPIC_API_KEY is not set"):
        claude_client.get_client()


def test_generate_summary_sends_document_text_and_returns_response_text(monkeypatch):
    monkeypatch.setattr(claude_client.settings, "anthropic_api_key", "sk-ant-fake-key")

    mock_client = MagicMock()
    mock_client.messages.create.return_value = _fake_text_response("This document is about X.")
    monkeypatch.setattr(claude_client, "_client", mock_client)

    result = claude_client.generate_summary("Some extracted document text.")

    assert result.text == "This document is about X."
    assert result.cut_off is False
    call_kwargs = mock_client.messages.create.call_args.kwargs
    assert "Some extracted document text." in call_kwargs["messages"][0]["content"]


def test_answer_question_includes_all_context_chunks_in_prompt(monkeypatch):
    monkeypatch.setattr(claude_client.settings, "anthropic_api_key", "sk-ant-fake-key")

    mock_client = MagicMock()
    mock_client.messages.create.return_value = _fake_text_response("The answer is 12%.")
    monkeypatch.setattr(claude_client, "_client", mock_client)

    result = claude_client.answer_question(
        "What was the growth?", ["Chunk about growth.", "Unrelated chunk."]
    )

    assert result.text == "The answer is 12%."
    assert result.cut_off is False
    prompt = mock_client.messages.create.call_args.kwargs["messages"][0]["content"]
    assert "Chunk about growth." in prompt
    assert "Unrelated chunk." in prompt
    assert "What was the growth?" in prompt


def test_empty_model_response_is_an_error(monkeypatch):
    mock_client = MagicMock()
    mock_client.messages.create.return_value = _fake_text_response("  \n")
    monkeypatch.setattr(claude_client, "_client", mock_client)

    with pytest.raises(RuntimeError, match="empty response"):
        claude_client.generate_summary("Text.")
    with pytest.raises(RuntimeError, match="empty response"):
        claude_client.answer_question("Question?", ["Chunk."])


def test_response_stopped_by_the_token_limit_is_marked_as_cut_off(monkeypatch):
    mock_client = MagicMock()
    mock_client.messages.create.return_value = _fake_text_response("The lease", "max_tokens")
    monkeypatch.setattr(claude_client, "_client", mock_client)

    assert claude_client.generate_summary("Text.").cut_off is True
    assert claude_client.answer_question("Question?", ["Chunk."]).cut_off is True


REQUEST = httpx.Request("POST", "https://api.anthropic.com/v1/messages")


def _status_error(
    error_class: type[anthropic.APIStatusError], status: int, message: str
) -> anthropic.APIStatusError:
    return error_class(
        f"Error code: {status} - {message}",
        response=httpx.Response(status, request=REQUEST),
        body={"type": "error", "error": {"type": "some_error", "message": message}},
    )


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (
            _status_error(anthropic.BadRequestError, 400, "Your credit balance is too low."),
            "Your credit balance is too low.",
        ),
        (_status_error(anthropic.RateLimitError, 429, "organization secret-org"), "rate limit"),
        (_status_error(anthropic.AuthenticationError, 401, "invalid x-api-key"), "API key"),
        (_status_error(anthropic.InternalServerError, 529, "Overloaded"), "overloaded"),
        (anthropic.APITimeoutError(REQUEST), "took too long"),
        (anthropic.APIConnectionError(request=REQUEST), "couldn't connect"),
    ],
)
def test_api_errors_become_readable_runtime_errors(monkeypatch, error, expected):
    mock_client = MagicMock()
    mock_client.messages.create.side_effect = error
    monkeypatch.setattr(claude_client, "_client", mock_client)

    for call in (
        lambda: claude_client.generate_summary("Text."),
        lambda: claude_client.answer_question("Question?", ["Chunk."]),
    ):
        with pytest.raises(RuntimeError, match=expected) as raised:
            call()
        assert "secret-org" not in str(raised.value)
