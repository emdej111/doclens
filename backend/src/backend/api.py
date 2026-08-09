"""DocLens FastAPI backend.

Endpoints:
  POST   /api/upload             - upload a PDF, extract + chunk + summarize
  POST   /api/ask                - ask a question about a previously uploaded PDF
  GET    /api/documents          - list the session's uploaded documents
  DELETE /api/documents/{doc_id} - remove a document from memory
  GET    /api/health             - liveness check

Documents live in an in-memory store for the lifetime of the process — there
is no database. Restarting the backend clears everything, which is expected
for this demo app.

Every document endpoint needs an X-Session-ID header with a random UUID made by
the client, and only touches that session's documents. This keeps visitors from
mixing by accident. It is not authentication: whoever knows an ID can use it.
"""

import uuid
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, FastAPI, File, Header, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware

from src.backend import claude_client
from src.backend.config import settings
from src.backend.pdf_utils import extract_text_from_pdf
from src.backend.rag import TfidfIndex, chunk_text
from src.backend.schemas import (
    AskRequest,
    AskResponse,
    DocumentInfo,
    SourceChunk,
)

NO_MATCH_ANSWER = (
    "No answer found in this document: nothing in it matches the words in your question. "
    "Try rephrasing it with words the document uses, in the document's language."
)

app = FastAPI(title="DocLens API", version="1.0.0")

# Streamlit runs on a different port during local dev.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@dataclass
class DocumentRecord:
    info: DocumentInfo
    index: TfidfIndex


# Session ID -> document ID -> document.
DOCUMENT_STORE: dict[str, dict[str, DocumentRecord]] = {}


def get_session_id(x_session_id: Annotated[str | None, Header()] = None) -> str:
    """Require a random (version 4) UUID, so no client can use a guessable session ID."""
    try:
        session_id = uuid.UUID(x_session_id or "")
    except ValueError:
        session_id = None
    if session_id is None or session_id.version != 4:
        raise HTTPException(
            status_code=400, detail="The X-Session-ID header must be a random (version 4) UUID."
        )
    return str(session_id)


SessionId = Annotated[str, Depends(get_session_id)]


def _find_document(session_id: str, document_id: str) -> DocumentRecord:
    """Return a document of this session.

    Another session's document gives the same 404 as one that doesn't exist, so the
    response never reveals that it does.
    """
    record = DOCUMENT_STORE.get(session_id, {}).get(document_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Document not found. Upload it again.")
    return record


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/api/upload", response_model=DocumentInfo)
async def upload_document(session_id: SessionId, file: UploadFile = File(...)) -> DocumentInfo:
    if file.content_type != "application/pdf" and not (file.filename or "").lower().endswith(
        ".pdf"
    ):
        raise HTTPException(status_code=400, detail="Only PDF files are supported.")

    file_bytes = await file.read()
    if not file_bytes:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")

    try:
        extracted = extract_text_from_pdf(file_bytes)
    except Exception as exc:  # pdfplumber can raise a variety of parser errors
        raise HTTPException(status_code=400, detail=f"Could not parse PDF: {exc}") from exc

    if not extracted.full_text:
        raise HTTPException(
            status_code=422,
            detail=(
                "No extractable text found in this PDF. It may be a scanned "
                "image without an OCR text layer, which this app doesn't support."
            ),
        )

    chunks = chunk_text(extracted.full_text, settings.chunk_size, settings.chunk_overlap)
    index = TfidfIndex.build(chunks)

    truncated = len(extracted.full_text) > settings.max_summary_chars
    summary_source = extracted.full_text[: settings.max_summary_chars]

    try:
        summary = claude_client.generate_summary(summary_source)
    except RuntimeError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    document_id = str(uuid.uuid4())
    info = DocumentInfo(
        document_id=document_id,
        filename=file.filename or "document.pdf",
        num_pages=extracted.num_pages,
        num_chunks=len(chunks),
        summary=summary.text,
        truncated_for_summary=truncated,
        pages_without_text=extracted.pages_without_text,
        summary_cut_off=summary.cut_off,
    )
    DOCUMENT_STORE.setdefault(session_id, {})[document_id] = DocumentRecord(info=info, index=index)
    return info


@app.post("/api/ask", response_model=AskResponse)
def ask_question(request: AskRequest, session_id: SessionId) -> AskResponse:
    record = _find_document(session_id, request.document_id)

    top_k = request.top_k or settings.top_k_chunks
    results = record.index.query(request.question, top_k)

    if not results:
        return AskResponse(answer=NO_MATCH_ANSWER, answer_cut_off=False, sources=[])

    context_chunks = [chunk for _, _, chunk in results]

    try:
        answer = claude_client.answer_question(request.question, context_chunks)
    except RuntimeError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    sources = [
        SourceChunk(chunk_index=idx, score=round(score, 4), text=chunk)
        for idx, score, chunk in results
    ]
    return AskResponse(answer=answer.text, answer_cut_off=answer.cut_off, sources=sources)


@app.get("/api/documents", response_model=list[DocumentInfo])
def list_documents(session_id: SessionId) -> list[DocumentInfo]:
    return [record.info for record in DOCUMENT_STORE.get(session_id, {}).values()]


@app.delete("/api/documents/{document_id}")
def delete_document(document_id: str, session_id: SessionId) -> dict[str, str]:
    _find_document(session_id, document_id)
    del DOCUMENT_STORE[session_id][document_id]
    return {"status": "deleted"}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("src.backend.api:app", host=settings.backend_host, port=settings.backend_port)