# Implementation Plan

> **Living document** — updated to reflect the current state of the codebase.
> Scaffold code has been replaced with descriptions of what is actually implemented.

---

## Project Structure

```
vector/
├── docker-compose.yml          # qdrant + pipeline + ollama + ui (+ jupyter profile)
├── Dockerfile                  # multi-stage: base → dev (live mount) → prod (COPY)
├── requirements.txt
├── .env.example                # copy to .env — never commit .env
├── config.py                   # single Config class, reads all env vars
├── main.py                     # CLI: confluence | pdf | docx | web | github
├── query.py                    # quick CLI query tool (for testing retrieval)
├── jira_client.py              # live Jira ticket fetch (not indexed into Qdrant)
├── data/                       # host-mounted volume for PDFs and DOCX files
├── ingestion/
│   ├── loaders/
│   │   ├── confluence.py       # Atlassian REST API, incremental sync, markdownify
│   │   ├── pdf.py              # PyMuPDF + pdfplumber (tables → Markdown)
│   │   ├── docx.py             # python-docx (headings, tables, lists → Markdown)
│   │   ├── web.py              # Crawl4AI headless Chromium, single page or crawl
│   │   └── github.py           # git clone --depth=1, language-aware chunking
│   ├── chunker.py              # source-aware dispatch: heading-split / page-group / code / generic
│   ├── pipeline.py             # run_confluence | run_pdf | run_docx | run_web | run_github
│   └── state.py                # JSON timestamps for incremental Confluence sync
├── embedding/
│   └── embedder.py             # BAAI/bge-m3 via HuggingFace, self-hosted, 1024-dim
├── storage/
│   └── vector_store.py         # Qdrant client, collection bootstrap, upsert, wait_for_qdrant
├── retrieval/
│   └── retriever.py            # similarity_search_with_score, optional source filter
├── ui/
│   └── app.py                  # Streamlit RAG chat — Jira-aware, streams Ollama responses
└── eval/
    └── evaluate.py             # RAGAS evaluation (context_recall, faithfulness)
```

---

## Environment Variables

| Variable | Required | Description |
|----------|----------|-------------|
| `QDRANT_URL` | yes | Set automatically by docker-compose (`http://qdrant:6333`) |
| `QDRANT_COLLECTION` | no | Default: `knowledge_base` |
| `CONFLUENCE_URL` | if using Confluence | `https://yourcompany.atlassian.net/wiki` |
| `CONFLUENCE_USERNAME` | if using Confluence | Atlassian account email |
| `CONFLUENCE_API_KEY` | if using Confluence | Atlassian API token |
| `CONFLUENCE_SPACE_KEYS` | if using Confluence | Comma-separated space keys, e.g. `ENG,OPS` |
| `JIRA_URL` | if using Jira chat | `https://yourcompany.atlassian.net` (no `/wiki`) — reuses Confluence credentials |
| `GITHUB_TOKEN` | private repos only | Personal access token with `repo` scope |
| `EMBEDDING_MODEL` | no | Default: `BAAI/bge-m3` |
| `OLLAMA_URL` | no | Default: `http://ollama:11434` (set by docker-compose) |
| `LLM_MODEL` | no | Default: `gemma4` — any model available in Ollama |
| `CHUNK_SIZE` | no | Default: `512` |
| `CHUNK_OVERLAP` | no | Default: `64` |

---

## Phase 0 — Environment ✅

Everything runs in Docker. No Python or Node on the host.

```bash
cp .env.example .env
# fill in CONFLUENCE_*, JIRA_URL, GITHUB_TOKEN as needed

docker compose up -d
# qdrant, pipeline, ollama, and ui all start
# ollama auto-pulls gemma4 (or LLM_MODEL) on first boot

docker compose exec pipeline bash   # shell into pipeline container
docker compose logs -f ui            # watch UI logs
```

**Services:**

| Service | Host port | Purpose |
|---------|-----------|---------|
| `qdrant` | 6333 | Vector DB + REST API + dashboard |
| `pipeline` | — | Ingestion container (live-mounted source) |
| `ollama` | 11435 | Local LLM server (model stored in named volume) |
| `ui` | 8501 | Streamlit RAG chat |
| `jupyter` | 8888 | Exploration — `docker compose --profile jupyter up` |

**Key design decisions:**
- Qdrant point IDs use `uuid.uuid5(uuid.NAMESPACE_DNS, text)` — hex hashes were rejected by Qdrant v1.9+
- HuggingFace model cache is in a named volume (`model_cache`) so the model downloads once
- Ollama model cache is in `ollama_models` volume — model persists across restarts
- Ollama's entrypoint starts `ollama serve`, waits for readiness, then pulls `$LLM_MODEL`

---

## Phase 1 — Loaders ✅

All loaders return `list[Document]` with a `source` field in metadata. The chunker dispatches on `source`.

### Confluence (`ingestion/loaders/confluence.py`)
- Atlassian REST API v2 (`/api/v2/spaces`, `/api/v2/pages`)
- Pages converted from HTML → Markdown via `markdownify`
- Incremental sync: stores last-run timestamp per space key in `state/` (JSON files)
- `--full` flag bypasses the timestamp and reloads everything
- Metadata: `source`, `title`, `url`, `breadcrumb`, `space_key`, `page_id`, `updated_at`

### PDF (`ingestion/loaders/pdf.py`)
- PyMuPDF extracts text per page; pdfplumber extracts tables and converts to Markdown
- All pages of a file are concatenated with `[Page N]` markers **before** chunking — avoids cuts at page breaks
- Metadata: `source`, `file`, `file_path`, `page`, `total_pages`

### DOCX (`ingestion/loaders/docx.py`)
- python-docx processes headings (→ `#` Markdown), tables (→ Markdown), lists (→ `- ` / `1. `)
- Heading structure is preserved so the heading-split chunker works correctly
- Metadata: `source`, `file`, `file_path`

### Web (`ingestion/loaders/web.py`)
- Crawl4AI with headless Chromium — handles JavaScript-rendered pages
- Single URL or recursive site crawl with a configurable page cap (`--max-pages`)
- Metadata: `source`, `url`, `title`

### GitHub (`ingestion/loaders/github.py`)
- `git clone --depth=1` into a temp directory (cleaned up after ingestion)
- Walks all files, skips: `.git`, `node_modules`, `vendor`, `__pycache__`, `dist`, `build`, `.venv`, files > 150 KB
- Language-aware chunking via `RecursiveCharacterTextSplitter.from_language()` — chunks don't cut mid-function
- Supported: Python, JS, TS, Java, Go, Ruby, Rust, C, C++, C#, Kotlin, Scala, Swift, PHP, Markdown, HTML + plain text/config
- Private repos: inject `GITHUB_TOKEN` into the HTTPS clone URL
- Metadata: `source`, `repo`, `branch`, `file`, `language`, `title`

---

## Phase 2 — Chunking ✅

`ingestion/chunker.py` dispatches on `doc.metadata["source"]`:

| Source | Strategy |
|--------|----------|
| `confluence`, `docx` | `MarkdownHeaderTextSplitter` (h1–h4) → `RecursiveCharacterTextSplitter`. Each chunk is prefixed with its breadcrumb path so it carries context when retrieved standalone. |
| `pdf` | Pages grouped by file → concatenated with `[Page N]` markers → `RecursiveCharacterTextSplitter`. Splitting after grouping avoids sentence cuts at page boundaries. |
| `github` | `RecursiveCharacterTextSplitter.from_language(language)` keyed on `doc.metadata["language"]`. Falls back to generic splitter for plain text/config files. |
| everything else | `RecursiveCharacterTextSplitter` with project-wide `CHUNK_SIZE` / `CHUNK_OVERLAP`. |

All chunks get a `chunk_hash` field: `str(uuid.uuid5(uuid.NAMESPACE_DNS, text))` — used as the Qdrant point ID, enabling idempotent upserts.

---

## Phase 3 — Embedding + Storage ✅

### `embedding/embedder.py`
- Model: `BAAI/bge-m3` (1024-dim, multilingual, strong for technical content)
- Runs on CPU inside the container; set `EMBEDDING_DEVICE=cuda` for GPU
- `normalize_embeddings=True` — required for COSINE distance to work correctly
- Model cached in the `model_cache` Docker volume

### `storage/vector_store.py`
- Qdrant collection: `knowledge_base`, COSINE distance, 1024-dim vectors
- `wait_for_qdrant()` — exponential backoff on startup (no healthcheck in distroless image)
- `upsert()` — uses `chunk_hash` as point ID; re-ingesting the same content is a no-op

---

## Phase 4 — Pipeline Orchestration ✅

`ingestion/pipeline.py` exposes one `run_*` function per source type, all following the same pattern:

```
loader.load_*()  →  chunker.chunk_documents()  →  storage.upsert()
```

`main.py` wires the CLI:

```bash
python main.py confluence [--full | --list-spaces]
python main.py pdf <path-or-dir>
python main.py docx <path-or-dir>
python main.py web <url> [--crawl] [--max-pages N]
python main.py github <repo-url> [--branch BRANCH]
```

---

## Phase 5 — Retrieval ✅

`retrieval/retriever.py` wraps `QdrantVectorStore.similarity_search_with_score()`:
- Returns `list[dict]` with `text`, `score`, `title`, `url`, `source`, `breadcrumb`, `file`, `page`
- Optional `source` filter via a Qdrant `FieldCondition` on `metadata.source`
- `query.py` provides a quick CLI for testing retrieval outside the UI

---

## Phase 6 — RAG Chat UI ✅

`ui/app.py` — Streamlit chat with streaming LLM responses.

**Flow for a plain question:**
1. Retrieve top-k chunks from Qdrant
2. Build numbered context: `[Source N — title (source)]\ntext`
3. Stream Ollama response with a Q&A system prompt
4. Render streamed answer; sources collapse into an expander below

**Flow when a Jira ticket ID is detected** (pattern `[A-Z]+-\d+` anywhere in the message):
1. Fetch ticket live from `jira_client.fetch_ticket()` — summary, description, type, status, priority
2. Enrich the Qdrant search query with the ticket text for better chunk retrieval
3. Switch to an implementation-focused system prompt that includes ticket details
4. Stream implementation plan; ticket details + sources in separate expanders below

**Sidebar controls:** chunk count (k), source filter (All / Confluence / PDF / DOCX / Web / GitHub), model name (editable, overrides `LLM_MODEL` at runtime).

### `jira_client.py`
- Uses `JIRA_URL` + existing Confluence credentials (same Atlassian account)
- Parses Atlassian Document Format (ADF) to plain text recursively
- Tickets are fetched live — not pre-indexed into Qdrant

---

## Phase 7 — Evaluation ⬜

RAGAS evaluation against a ground-truth QA set. Not yet run against the current data.

```bash
# install eval deps (not in base image)
pip install ragas datasets

python eval/evaluate.py --qa eval/qa_pairs.json
```

`eval/qa_pairs.json` format:
```json
[
  {"question": "How do we handle API authentication?", "ground_truth": "We use OAuth2..."},
  {"question": "What is the onboarding process?",      "ground_truth": "New hires complete..."}
]
```

Target baseline: `context_recall > 0.7`, `faithfulness > 0.8`.

The eval script needs updating to call the local Ollama model instead of an OpenAI LLM for the RAGAS judge — this is the remaining work for this phase.

---

## Milestones

- [x] Phase 0: Docker environment — all services start, Qdrant ready, Ollama auto-pulls model
- [x] Phase 1: All loaders — Confluence (incremental), PDF, DOCX, Web, GitHub
- [x] Phase 2: Source-aware chunking — heading-split, page-grouped PDF, language-aware code
- [x] Phase 3: Qdrant running, bge-m3 embeddings, UUID point IDs, idempotent upsert
- [x] Phase 4: Full pipeline — all source types ingestable via `main.py`
- [x] Phase 5: Retrieval with source filtering, `query.py` CLI
- [x] Phase 6: Streamlit RAG chat — streaming Ollama, Jira ticket detection, source expanders
- [ ] Phase 7: RAGAS eval — update judge to use local LLM, run baseline, document scores
- [ ] Production: pin image versions, resource limits, Qdrant snapshot backups, auth on UI
