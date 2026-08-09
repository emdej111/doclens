import uuid
from pathlib import Path
from unittest.mock import MagicMock

import anthropic
import httpx
import pytest
from fastapi.testclient import TestClient

from src.backend import api, claude_client
from src.backend.claude_client import ModelReply

FIXTURE_PDF = Path(__file__).parent / "fixtures" / "sample.pdf"


@pytest.fixture(autouse=True)
def clear_document_store():
    """The API keeps documents in a module-level in-memory dict. Reset it
    around every test so upload/list/delete tests don't leak into each
    other regardless of run order."""
    api.DOCUMENT_STORE.clear()
    yield
    api.DOCUMENT_STORE.clear()


# Taken before mock_claude replaces it, for tests that need the real error handling.
real_generate_summary = claude_client.generate_summary


@pytest.fixture(autouse=True)
def mock_claude(monkeypatch):
    """Every test in this file runs against a mocked Claude client so the
    test suite never makes a real, billed API call."""
    monkeypatch.setattr(
        api.claude_client,
        "generate_summary",
        lambda text: ModelReply(text="A short summary.", cut_off=False),
    )
    monkeypatch.setattr(
        api.claude_client,
        "answer_question",
        lambda question, chunks: ModelReply(text="A grounded answer.", cut_off=False),
    )


@pytest.fixture
def client():
    return _new_visitor()


@pytest.fixture
def other_client():
    return _new_visitor()


def _new_visitor() -> TestClient:
    return TestClient(api.app, headers={"X-Session-ID": str(uuid.uuid4())})


def _upload_sample(visitor: TestClient) -> dict:
    with FIXTURE_PDF.open("rb") as f:
        response = visitor.post("/api/upload", files={"file": ("sample.pdf", f, "application/pdf")})
    assert response.status_code == 200
    return response.json()


def test_health_check(client):
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_upload_pdf_returns_summary_and_metadata(client):
    with FIXTURE_PDF.open("rb") as f:
        response = client.post(
            "/api/upload", files={"file": ("sample.pdf", f, "application/pdf")}
        )

    assert response.status_code == 200
    body = response.json()
    assert body["filename"] == "sample.pdf"
    assert body["num_pages"] == 2
    assert body["summary"] == "A short summary."
    assert body["truncated_for_summary"] is False
    assert body["pages_without_text"] == []
    assert body["summary_cut_off"] is False
    assert "document_id" in body


def test_upload_reports_which_pages_were_not_read(client):
    with (FIXTURE_PDF.parent / "partially_scanned.pdf").open("rb") as f:
        response = client.post("/api/upload", files={"file": ("p.pdf", f, "application/pdf")})

    assert response.status_code == 200
    assert response.json()["pages_without_text"] == [2, 3]


def test_upload_rejects_non_pdf_file(client):
    response = client.post(
        "/api/upload", files={"file": ("notes.txt", b"just some text", "text/plain")}
    )
    assert response.status_code == 400


def test_upload_rejects_empty_file(client):
    response = client.post(
        "/api/upload", files={"file": ("empty.pdf", b"", "application/pdf")}
    )
    assert response.status_code == 400


def test_claude_api_error_reaches_the_browser_with_its_reason(client, monkeypatch):
    anthropic_client = MagicMock()
    anthropic_client.messages.create.side_effect = anthropic.BadRequestError(
        "Error code: 400",
        response=httpx.Response(400, request=httpx.Request("POST", "https://example.com")),
        body={"error": {"message": "Your credit balance is too low."}},
    )
    monkeypatch.setattr(claude_client, "_client", anthropic_client)
    monkeypatch.setattr(claude_client, "generate_summary", real_generate_summary)

    with FIXTURE_PDF.open("rb") as f:
        response = client.post(
            "/api/upload",
            files={"file": ("sample.pdf", f, "application/pdf")},
            headers={"Origin": "https://frontend.example"},
        )

    assert response.status_code == 500
    assert "Your credit balance is too low." in response.json()["detail"]
    # Without this header the browser hides the response from the frontend.
    assert response.headers["access-control-allow-origin"] == "*"


def test_full_upload_then_ask_flow(client):
    with FIXTURE_PDF.open("rb") as f:
        upload_response = client.post(
            "/api/upload", files={"file": ("sample.pdf", f, "application/pdf")}
        )
    document_id = upload_response.json()["document_id"]

    ask_response = client.post(
        "/api/ask", json={"document_id": document_id, "question": "What is the revenue growth?"}
    )

    assert ask_response.status_code == 200
    body = ask_response.json()
    assert body["answer"] == "A grounded answer."
    assert body["answer_cut_off"] is False
    assert len(body["sources"]) > 0
    assert "chunk_index" in body["sources"][0]
    assert "score" in body["sources"][0]


def test_question_without_a_match_gets_no_sources_and_no_model_call(client, monkeypatch):
    answer_question = MagicMock()
    monkeypatch.setattr(api.claude_client, "answer_question", answer_question)
    with FIXTURE_PDF.open("rb") as f:
        upload = client.post("/api/upload", files={"file": ("sample.pdf", f, "application/pdf")})

    response = client.post(
        "/api/ask", json={"document_id": upload.json()["document_id"], "question": "zzzqqq"}
    )

    assert response.status_code == 200
    assert response.json()["answer"].startswith("No answer found in this document")
    assert response.json()["sources"] == []
    answer_question.assert_not_called()


def test_cut_off_model_replies_are_flagged(client, monkeypatch):
    cut_off = ModelReply(text="The lease", cut_off=True)
    monkeypatch.setattr(api.claude_client, "generate_summary", lambda text: cut_off)
    monkeypatch.setattr(api.claude_client, "answer_question", lambda question, chunks: cut_off)

    with FIXTURE_PDF.open("rb") as f:
        upload = client.post(
            "/api/upload", files={"file": ("sample.pdf", f, "application/pdf")}
        ).json()
    answer = client.post(
        "/api/ask", json={"document_id": upload["document_id"], "question": "Revenue growth?"}
    ).json()

    assert upload["summary_cut_off"] is True
    assert answer["answer_cut_off"] is True


def test_ask_returns_404_for_unknown_document(client):
    response = client.post(
        "/api/ask", json={"document_id": "does-not-exist", "question": "Anything?"}
    )
    assert response.status_code == 404


def test_list_documents_reflects_uploads(client):
    assert client.get("/api/documents").json() == []

    with (FIXTURE_PDF.parent / "partially_scanned.pdf").open("rb") as f:
        upload = client.post("/api/upload", files={"file": ("sample.pdf", f, "application/pdf")})

    # Same data as the upload, so the summary and its warnings survive a page reload.
    assert upload.json()["summary"] == "A short summary."
    assert client.get("/api/documents").json() == [upload.json()]


def test_delete_document_removes_it_from_the_store(client):
    with FIXTURE_PDF.open("rb") as f:
        upload_response = client.post(
            "/api/upload", files={"file": ("sample.pdf", f, "application/pdf")}
        )
    document_id = upload_response.json()["document_id"]

    delete_response = client.delete(f"/api/documents/{document_id}")
    assert delete_response.status_code == 200
    assert delete_response.json() == {"status": "deleted"}
    assert client.get("/api/documents").json() == []


def test_delete_returns_404_for_unknown_document(client):
    response = client.delete("/api/documents/does-not-exist")
    assert response.status_code == 404


def test_sessions_list_only_their_own_documents(client, other_client):
    mine = _upload_sample(client)
    theirs = _upload_sample(other_client)

    assert client.get("/api/documents").json() == [mine]
    assert other_client.get("/api/documents").json() == [theirs]
    assert _new_visitor().get("/api/documents").json() == []


def test_another_sessions_document_looks_like_it_does_not_exist(client, other_client, monkeypatch):
    document_id = _upload_sample(client)["document_id"]
    missing_id = str(uuid.uuid4())
    answer_question = MagicMock()
    monkeypatch.setattr(api.claude_client, "answer_question", answer_question)

    def ask(target_id: str) -> httpx.Response:
        return other_client.post(
            "/api/ask", json={"document_id": target_id, "question": "Revenue growth?"}
        )

    def delete(target_id: str) -> httpx.Response:
        return other_client.delete(f"/api/documents/{target_id}")

    for request in (ask, delete):
        foreign, missing = request(document_id), request(missing_id)
        assert foreign.status_code == missing.status_code == 404
        assert foreign.json() == missing.json()

    answer_question.assert_not_called()


def test_another_session_cannot_delete_a_document(client, other_client):
    document = _upload_sample(client)
    _upload_sample(other_client)

    other_client.delete(f"/api/documents/{document['document_id']}")

    assert client.get("/api/documents").json() == [document]


@pytest.mark.parametrize("session_id", [None, "", "1", "not-a-uuid", str(uuid.uuid1())])
def test_document_endpoints_require_a_random_session_id(session_id):
    headers = {} if session_id is None else {"X-Session-ID": session_id}
    visitor = TestClient(api.app, headers=headers)

    responses = [
        visitor.get("/api/documents"),
        visitor.delete("/api/documents/any"),
        visitor.post("/api/ask", json={"document_id": "any", "question": "Q?"}),
        visitor.post("/api/upload", files={"file": ("a.pdf", b"%PDF", "application/pdf")}),
    ]

    assert [response.status_code for response in responses] == [400] * 4
    assert api.DOCUMENT_STORE == {}


def test_browsers_may_send_the_session_header(client):
    response = client.options(
        "/api/documents",
        headers={
            "Origin": "https://frontend.example",
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "x-session-id",
        },
    )
    assert response.status_code == 200
    assert "x-session-id" in response.headers["access-control-allow-headers"].lower()
