# Muninn

> *In Norse mythology, Muninn is Odin's raven of memory — sent out each day to gather knowledge from the world and return with it.*

A self-hosted RAG pipeline that ingests your codebase, docs, and tickets into a vector database and lets you query them through a local LLM.

## Document Sources

| Source | Status | Loader |
|--------|--------|--------|
| Confluence | ✅ implemented | REST API + markdownify |
| PDF | ✅ implemented | PyMuPDF + pdfplumber |
| DOCX | ✅ implemented | python-docx |
| Websites | ✅ implemented | Crawl4AI (headless Chromium) |
| GitHub repos | ✅ implemented | git clone + language-aware chunking |

## Architecture Overview

```
┌─────────────────────────────────────────────────────────┐
│                    Document Sources                      │
│  Confluence  │  Websites  │  PDFs  │  DOCX  │  Others  │
└──────────────────────────┬──────────────────────────────┘
                           │
                    ┌──────▼──────┐
                    │  Ingestion  │  (loaders per source type)
                    └──────┬──────┘
                           │
                    ┌──────▼──────┐
                    │   Parsing   │  (extract clean text + metadata)
                    └──────┬──────┘
                           │
                    ┌──────▼──────┐
                    │  Chunking   │  (split, overlap, strategy by type)
                    └──────┬──────┘
                           │
                    ┌──────▼──────┐
                    │  Embedding  │  (bge-m3, self-hosted)
                    └──────┬──────┘
                           │
                    ┌──────▼──────┐
                    │  Vector DB  │  (store vectors + metadata)
                    └──────┬──────┘
                           │
                    ┌──────▼──────┐
                    │  Local LLM  │  (Ollama + Gemma 4, RAG synthesis)
                    └─────────────┘
```

## Quick Start (Development)

```bash
cp .env.example .env
# fill in CONFLUENCE_URL, CONFLUENCE_USERNAME, CONFLUENCE_API_KEY, CONFLUENCE_SPACE_KEYS

docker compose up -d               # starts Qdrant + pipeline container
docker compose exec pipeline bash  # shell inside the pipeline container
```

### Confluence ingestion

```bash
# List all spaces your credentials can access — use this to find the right space keys
python main.py confluence --list-spaces

# Ingest specific spaces — edit CONFLUENCE_SPACE_KEYS in .env (comma-separated)
# Example: CONFLUENCE_SPACE_KEYS=IT,ENG,OPS
python main.py confluence --full        # full load
python main.py confluence               # incremental — only pages changed since last run
```

> To ingest only certain spaces, set `CONFLUENCE_SPACE_KEYS` in `.env` to a
> comma-separated list of space keys. Leave out any spaces you don't want indexed.

### PDF ingestion

Drop files into `./data/` on the host (it is mounted at `/data` inside the container).

```bash
# single file
python main.py pdf /data/report.pdf

# entire directory (recursive)
python main.py pdf /data/
```

Tables are extracted via pdfplumber and converted to Markdown. Pages are
concatenated before chunking so chunks never cut mid-sentence at a page break.
Each chunk carries the originating page number(s) in its metadata.

### DOCX ingestion

```bash
# single file
python main.py docx /data/manual.docx

# entire directory (recursive)
python main.py docx /data/
```

Word heading styles (`Heading 1–5`, `Title`) are converted to Markdown `#` headings,
tables to Markdown tables, and lists to `- ` / `1. ` syntax. Chunking then splits
by heading hierarchy — same strategy as Confluence.

### GitHub ingestion

**Setup** — for private repos only, add to `.env`:
```
GITHUB_TOKEN=ghp_yourtoken
```
Public repos need no token.

```bash
# public repo (default branch: main)
python main.py github https://github.com/org/repo

# specific branch
python main.py github https://github.com/org/repo --branch develop

# private repo (GITHUB_TOKEN must be set)
python main.py github https://github.com/org/private-repo
```

The loader clones with `--depth=1` (fast, no history), walks all files, and uses LangChain's language-aware chunker so chunks don't cut mid-function or mid-class.

**Supported languages:** Python, JavaScript, TypeScript, Java, Go, Ruby, Rust, C, C++, C#, Kotlin, Scala, Swift, PHP, Markdown, HTML — plus plain text, YAML, TOML, JSON, and shell scripts.

**Automatically skipped:** `.git`, `node_modules`, `vendor`, `__pycache__`, `dist`, `build`, `.next`, `.venv`, and files larger than 150 KB.

After ingestion, you can filter to GitHub-only results from the sidebar (**Source → GitHub**) or via CLI:
```bash
python query.py "how is auth handled" --source github
```

### Web ingestion

```bash
# single page
python main.py web https://example.com/docs/intro

# multiple pages at once
python main.py web https://a.com https://b.com

# crawl an entire site (follows internal links)
python main.py web https://docs.example.com --crawl

# crawl with a page cap
python main.py web https://docs.example.com --crawl --max-pages 100
```

### Querying

```bash
# search from inside the container
python query.py "your question here"
python query.py "api keys" --source confluence
python query.py "onboarding process" --k 10

# or open the Qdrant dashboard in your browser:
# http://localhost:6333/dashboard
```

### Jira-aware chat

**Setup** — add to `.env`:
```
JIRA_URL=https://yourcompany.atlassian.net   # no /wiki suffix
```
Jira uses the same credentials as Confluence (`CONFLUENCE_USERNAME` and `CONFLUENCE_API_KEY`), so no extra token is needed.

In the chat UI, mention any Jira ticket ID in your message:

> "go for PROJ-123 and implement it based on our codebase"  
> "what do I need to do for ticket ENG-456?"  
> "help me implement PROJ-99 — check if we already have something similar"

**What happens:**
1. The ticket ID is detected automatically (pattern `[A-Z]+-\d+`)
2. The Jira ticket is fetched live — summary, description, type, status, priority
3. The ticket text is used to enrich the Qdrant vector search, so retrieved chunks are relevant to the actual task
4. Gemma 4 (or your configured `LLM_MODEL`) synthesizes a concrete implementation plan grounded in your codebase and docs
5. The ticket details and source references are shown in collapsible sections below the answer

Jira tickets are **not** pre-indexed into Qdrant — they are fetched on demand at query time, so the answer always reflects the current ticket state.

### Evaluation

Create a JSON file with question/answer pairs, then run RAGAS:

```bash
# install eval deps first (not in base image)
pip install -r requirements-eval.txt

python eval/evaluate.py --qa eval/qa_pairs.json
```

`eval/qa_pairs.json` format:
```json
[
  {"question": "What is the onboarding process?", "ground_truth": "New hires complete..."},
  {"question": "How do we handle API authentication?", "ground_truth": "We use OAuth2..."}
]
```

Target baseline: `context_recall > 0.7`.

```bash
# optional: Jupyter for exploration
docker compose --profile jupyter up -d
# open http://localhost:8888
```

## Docker Services

| Service | Dev | Prod | Purpose |
|---------|-----|------|---------|
| `qdrant` | `localhost:6333` | internal only | Vector database |
| `pipeline` | live-reload mount | built image | Ingestion + embedding |
| `ollama` | `localhost:11435` | internal only | Local LLM (Gemma 4) |
| `ui` | `localhost:8501` | `localhost:8501` | Streamlit RAG chat UI |
| `jupyter` | `localhost:8888` (profile) | — | Interactive exploration |

On first start, the `ollama` service automatically pulls `gemma4` (or whatever `LLM_MODEL` is set to in `.env`). The model is cached in the `ollama_models` volume — subsequent restarts skip the download. To switch models, update `LLM_MODEL` in `.env` and restart; it will be pulled automatically.

> GPU acceleration: uncomment the `deploy.resources.reservations` block in `docker-compose.yml` for NVIDIA GPU support.

## Files in This Directory

| File | Description |
|------|-------------|
| `README.md` | This overview |
| `tools.md` | Tool options and recommendations for each layer |
| `best-practices.md` | Chunking, embedding, and retrieval best practices |
| `implementation-plan.md` | Step-by-step build plan with code scaffolding |
| `Dockerfile` | Multi-stage image: `dev` (live mount) and `prod` (built) |
| `docker-compose.yml` | Dev environment |
| `docker-compose.prod.yml` | Prod overrides |
| `requirements.txt` | Python dependencies |
| `.env.example` | Environment variable template |
