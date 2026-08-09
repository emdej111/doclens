"""Thin wrapper around the Anthropic SDK for DocLens' two AI calls:
document summarization and RAG-grounded question answering.

Every failure is raised as a RuntimeError whose message is safe to show to users.
"""

import logging
from dataclasses import dataclass

import anthropic

from src.backend.config import settings

logger = logging.getLogger(__name__)

SUMMARY_MAX_TOKENS = 1024
ANSWER_MAX_TOKENS = 1024

_client: anthropic.Anthropic | None = None


@dataclass
class ModelReply:
    text: str
    cut_off: bool


def get_client() -> anthropic.Anthropic:
    global _client
    if _client is None:
        if not settings.anthropic_api_key:
            raise RuntimeError(
                "ANTHROPIC_API_KEY is not set. Copy .env.example to .env and add your key."
            )
        _client = anthropic.Anthropic(api_key=settings.anthropic_api_key)
    return _client


def generate_summary(document_text: str) -> ModelReply:
    """Summarize a document's extracted text into a concise overview."""
    return _request_reply(
        max_tokens=SUMMARY_MAX_TOKENS,
        system=(
            "You are a document analysis assistant. Summarize the document the "
            "user provides in 3-5 short paragraphs or a tight bullet list. Lead "
            "with what the document is and its purpose, then cover the key "
            "points, findings, or sections. Be concise and factual — don't "
            "speculate about content that isn't in the text. Respond in plain "
            "text only: no markdown formatting (no #, ##, **, -, or similar "
            "syntax), since the output is displayed as-is without a markdown "
            "renderer."
        ),
        prompt=f"Summarize this document:\n\n{document_text}",
    )


def answer_question(question: str, context_chunks: list[str]) -> ModelReply:
    """Answer a question about a document using only the retrieved chunks as context."""
    context = "\n\n---\n\n".join(
        f"[Excerpt {i + 1}]\n{chunk}" for i, chunk in enumerate(context_chunks)
    )

    return _request_reply(
        max_tokens=ANSWER_MAX_TOKENS,
        system=(
            "You are a document Q&A assistant. Answer the user's question using "
            "only the excerpts provided below — they were retrieved from a larger "
            "document as the most relevant sections. If the excerpts don't contain "
            "enough information to answer, say so plainly rather than guessing. "
            "Respond in plain text only: no markdown formatting (no #, ##, **, -, "
            "or similar syntax), since the output is displayed as-is without a "
            "markdown renderer."
        ),
        prompt=f"Document excerpts:\n\n{context}\n\nQuestion: {question}",
    )


def _request_reply(system: str, prompt: str, max_tokens: int) -> ModelReply:
    client = get_client()
    try:
        response = client.messages.create(
            model=settings.claude_model,
            max_tokens=max_tokens,
            system=system,
            messages=[{"role": "user", "content": prompt}],
        )
    except anthropic.APIError as exc:
        logger.error("Claude API request failed: %s: %s", type(exc).__name__, exc)
        raise RuntimeError(_describe_api_error(exc)) from exc
    return _to_reply(response)


def _describe_api_error(exc: anthropic.APIError) -> str:
    # Most original messages stay in the log only: rate limit errors, for example,
    # contain the organization ID, and this text reaches anonymous visitors.
    if isinstance(exc, anthropic.APITimeoutError):
        return "The Claude API took too long to answer. Please try again."
    if isinstance(exc, anthropic.APIConnectionError):
        return "The server couldn't connect to the Claude API. Please try again."
    if isinstance(exc, anthropic.RateLimitError):
        return "The Claude API rate limit was reached. Please try again in a minute."
    if isinstance(exc, (anthropic.AuthenticationError, anthropic.PermissionDeniedError)):
        return "The Claude API rejected the server's API key."
    if isinstance(exc, anthropic.APIStatusError) and exc.status_code >= 500:
        return "The Claude API is overloaded or unavailable. Please try again later."
    if isinstance(exc, anthropic.BadRequestError):
        # Covers an exhausted credit balance and a reached spending limit.
        return f"The Claude API refused the request: {_api_message(exc)}"
    return "The Claude API request failed."


def _api_message(exc: anthropic.APIError) -> str:
    if isinstance(exc.body, dict):
        error = exc.body.get("error")
        if isinstance(error, dict) and error.get("message"):
            return str(error["message"])
    return "no reason was given."


def _to_reply(response: anthropic.types.Message) -> ModelReply:
    text = "".join(block.text for block in response.content if block.type == "text").strip()
    if not text:
        raise RuntimeError("The AI model returned an empty response. Please try again.")
    return ModelReply(text=text, cut_off=response.stop_reason == "max_tokens")
