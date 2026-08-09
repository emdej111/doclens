# DocLens

[![Tests](https://github.com/emdej111/doclens/actions/workflows/tests.yml/badge.svg)](https://github.com/emdej111/doclens/actions/workflows/tests.yml)

AI-powered document analyzer — upload a PDF, get an instant summary, and ask questions about its contents in natural language.

**🔗 Live demo:** https://doclens.emdej111.workers.dev
**⚙️ Backend API:** https://doclens-lhfr.onrender.com/docs

The backend runs on a free instance that goes to sleep after about fifteen minutes of inactivity, so the first request can take up to a minute.

## What it does

DocLens lets you upload a PDF and immediately get:

- An **AI-generated summary** of the document
- A **chat interface** to ask follow-up questions about its content
- **Source-grounded answers** — every AI response links back to the exact passages it was drawn from, with a relevance score

It's built as a small end-to-end RAG (Retrieval-Augmented Generation) system: the backend chunks the document, retrieves the most relevant chunks for a given question, and asks Claude to answer using only that context.

## Tech stack

**Frontend** ([`frontend/`](./frontend))
- React + TypeScript + Vite
- TanStack Router (file-based routing) + TanStack Query
- Tailwind CSS + shadcn/ui
- Deployed on Cloudflare Workers

**Backend** ([`backend/`](./backend))
- FastAPI (Python)
- `pdfplumber` for text extraction
- Custom TF-IDF chunk retrieval (no vector DB — pure numpy)
- Anthropic API (Claude) for summarization and Q&A
- Deployed on Render

## Architecture

```mermaid
flowchart LR
    A["React frontend<br/>(Cloudflare Workers)"] -- HTTPS --> B["FastAPI backend<br/>(Render)"]
    B -- API call --> C["Claude API<br/>(Anthropic)"]
    B -- response --> A
    C -- response --> B
```

The frontend is a static SPA that talks to the backend over a REST API. The backend has no database — uploaded documents and their extracted chunks live in memory for the lifetime of the process, grouped by a random session ID that each browser creates for itself. This is a deliberate trade-off for a demo (see [Known limitations](#known-limitations)).

## API

| Method | Endpoint | Description |
|---|---|---|
| `POST` | `/api/upload` | Upload a PDF, get back its summary and metadata |
| `POST` | `/api/ask` | Ask a question about a previously uploaded document |
| `GET` | `/api/documents` | List documents held in the current session |
| `DELETE` | `/api/documents/{id}` | Remove a document |
| `GET` | `/api/health` | Health check |

Every endpoint except the health check needs an `X-Session-ID` header with a random (version 4) UUID, and works only with that session's documents. Another session's document returns the same 404 as one that doesn't exist.

Full request/response shapes are in [`frontend/src/lib/api.ts`](./frontend/src/lib/api.ts).

## Project structure

```
doclens/
├── .github/workflows/tests.yml   # CI for both parts
├── frontend/
│   ├── src/routes/               # pages (file-based routing)
│   ├── src/components/           # upload dialog and UI components
│   ├── src/lib/                  # API client, document store, demo data
│   └── wrangler.jsonc            # Cloudflare Worker name
└── backend/
    ├── src/backend/              # FastAPI app, PDF extraction, retrieval, Claude calls
    ├── src/frontend/             # small Streamlit UI for local development
    └── tests/
```

## Running locally

Both parts live in this repository: the web app in `frontend/` and the API in `backend/`. You'll need Node.js 22 for the frontend. Running the backend yourself is optional (the frontend already points at the deployed one).

```sh
git clone https://github.com/emdej111/doclens.git
cd doclens/frontend
npm install
npm run dev
```

To run the backend as well, you'll need Python 3.11 and an [Anthropic API key](https://console.anthropic.com/). In a second terminal, from the repository root:

```sh
cd backend
python3.11 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # then set ANTHROPIC_API_KEY
uvicorn src.backend.api:app --reload
```

Then change `API_BASE` in [`frontend/src/lib/api.ts`](./frontend/src/lib/api.ts) to `http://localhost:8000`. The other backend settings (model, chunking, summary length) are documented in [`backend/.env.example`](./backend/.env.example).

If the backend is unreachable, the app says so and offers to try again. To explore the UI without a live backend, click **Try demo** in the header: it switches to a **demo mode** with mock data. The app never enters demo mode on its own.

## Tests

```sh
# in frontend/
npm run lint && npx tsc --noEmit && npm test

# in backend/, with the virtual environment active
pip install pytest httpx
PYTHONPATH=. pytest tests/ -v
```

The Claude client is mocked, so the tests need no API key. GitHub Actions runs both suites on every push to `main` and on every pull request.

## Known limitations

This is a portfolio/demo project, not a production app:

- **No persistence** — documents exist only in the backend's memory. The free instance goes to sleep when nobody is using it, and then every uploaded document is gone. The same happens on a restart or redeploy.
- **No authentication** — each browser creates a random session ID, keeps it in `localStorage`, and sees only the documents uploaded with it. This is not real authentication: anyone who learns someone else's ID can list, question and delete their documents. It keeps visitors from accidentally seeing each other's documents; it does not stop an attacker. Don't upload anything confidential.
- **No rate limiting** — not hardened against abuse of the underlying Claude API.
- **No OCR** — a scanned PDF without a text layer won't work; the backend rejects it with an error message. If only some pages have no text, the rest is analysed and the app lists the pages it couldn't read.
- **Long documents are truncated for the summary** — only the first 60,000 characters are summarized. This doesn't happen silently: after the upload, the app notes that the summary is based on a truncated excerpt. Questions still search the full text.

These were conscious scope decisions to keep the project focused on the part it's meant to demonstrate: PDF processing, chunk retrieval, and LLM-grounded Q&A — rather than infrastructure that a demo doesn't need.

### About the live demo's "demo mode"

The public demo link talks to a real, deployed FastAPI backend when it's reachable and has API
credit available. Because this is an unauthenticated, publicly-linked demo, the backend's
Anthropic API spend is capped with a hard monthly limit — a deliberate cost-safety choice for a
project anyone can click into from a CV or LinkedIn post.

If that cap is hit, uploads and questions fail with a visible error. The app never replaces a failed
request with mock content. Visitors who just want to look around can click **Try demo** in the
header, which switches to sample documents and simulated answers. Uploading is turned off there, and
a banner marks the demo for as long as it is on
(see [`frontend/src/lib/documents-store.tsx`](./frontend/src/lib/documents-store.tsx)).

## Author

Built by [Monika Jurak](https://github.com/emdej111).
