# Best Practices

## 1. Document Ingestion

### Always extract and store rich metadata
Metadata is what makes retrieval precise. Store at minimum:

```python
metadata = {
    "source": "confluence",          # source system
    "doc_id": "PAGE-12345",          # original ID for dedup/update
    "title": "API Authentication",   # document title
    "url": "https://...",            # deep link back to source
    "last_modified": "2025-01-10",   # for staleness detection
    "author": "name@example.com",    # optional
    "tags": ["security", "api"],     # domain tags
    "language": "en",                # important for multilingual
}
```

### Deduplication before embedding
Embedding is expensive. Check if a document has changed before re-processing:

```python
import hashlib

def content_hash(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()

# Store hash in metadata; skip if unchanged
if stored_hash == content_hash(new_text):
    continue  # skip re-embedding
```

### Clean text before chunking
- Strip boilerplate (nav menus, footers, cookie banners)
- Normalize whitespace
- Remove HTML artifacts: `&nbsp;`, `&amp;`, etc.
- For Confluence: strip Confluence macros that add no semantic value

---

## 2. Chunking Strategy

### General rules
- **Chunk size 256–512 tokens** works well for most QA use cases
- **Overlap 10–15%** of chunk size (e.g., 50–75 tokens for 512 chunks) prevents context loss at boundaries
- Never cut in the middle of a sentence or code block

### Chunk by document structure first
Use document structure as natural boundaries before falling back to character counts:

```
H1 section → H2 section → H3 section → paragraph
```

For Confluence and HTML: use `MarkdownHeaderTextSplitter` or `HTMLHeaderTextSplitter` to respect heading hierarchy.

### Treat tables and code blocks differently
- **Tables**: keep entire table as one chunk; add a plain-text summary as a sibling chunk
- **Code blocks**: never split inside a code block; keep as atomic unit
- **Lists**: keep list items together with their heading

### Include context in the chunk text
For short chunks that lose context when isolated, prepend the document title or section heading:

```python
chunk_text = f"[{doc_title} > {section_heading}]\n\n{chunk_body}"
```

---

## 3. Embedding

### Use the same model for indexing and querying
Never mix embedding models. If you upgrade the model, re-embed the entire corpus.

### Batch your embedding calls
```python
# Good — batch
embeddings = model.embed_documents(texts)  # single API call for 100 texts

# Bad — loop
for text in texts:
    emb = model.embed_query(text)  # 100 separate API calls
```

### Normalize embeddings
Most vector DBs do this automatically with cosine similarity, but be explicit:

```python
import numpy as np
def normalize(v):
    return v / np.linalg.norm(v)
```

### Test embedding quality on your domain
Run a small eval before committing: embed 20–30 known question-answer pairs and check that the right chunks rank in top-3.

---

## 4. Vector Database

### Use hybrid search (vector + keyword)
Pure vector search misses exact keyword matches (product codes, names, IDs). Hybrid = BM25 + vector score combined:

```python
# Qdrant hybrid search example
from qdrant_client.models import SparseVector

results = client.query_points(
    collection_name="docs",
    query=dense_vector,
    sparse_query=SparseVector(indices=..., values=...),
)
```

Qdrant and Weaviate support this natively. In pgvector, combine with `tsvector` full-text search.

### Set appropriate HNSW parameters
Default HNSW settings are fine for <1M vectors. For larger corpora:

```python
# Qdrant collection config
vectors_config=VectorParams(
    size=1024,
    distance=Distance.COSINE,
    hnsw_config=HnswConfigDiff(m=16, ef_construct=100)
)
```

### Namespace / isolate by collection or tenant
Don't mix document types in one flat namespace. Use separate collections or payload filters:

```
collection: "confluence_docs"
collection: "product_pdfs"
collection: "website_pages"
```

Or use a `source_type` metadata field and filter at query time.

### Plan for updates and deletions
Documents change. Design for this from day one:

```python
# Delete old version before inserting new
client.delete(
    collection_name="docs",
    points_selector=FilterSelector(
        filter=Filter(must=[FieldCondition(key="doc_id", match=MatchValue(value="PAGE-123"))])
    )
)
# Then re-insert updated chunks
```

---

## 5. Retrieval (RAG Query Time)

### Retrieve more, then rerank
Retrieve top-20 by vector similarity, then rerank to top-5 with a cross-encoder. This dramatically improves answer quality.

```
Vector search: top-20 candidates
      ↓
Reranker: top-5 most relevant
      ↓
LLM: generate answer
```

### Add metadata filters to narrow search space
```python
results = vectorstore.similarity_search(
    query=user_question,
    k=20,
    filter={"source": "confluence", "language": "en"},
)
```

### Use query expansion / HyDE for sparse queries
For short or ambiguous queries, generate a hypothetical answer first (HyDE), then embed that for retrieval. Works well for technical docs.

```python
hypothetical = llm.invoke(f"Write a brief answer to: {user_question}")
results = vectorstore.similarity_search(hypothetical, k=10)
```

---

## 6. Observability and Evaluation

### Log every retrieval for offline eval
```python
log_entry = {
    "query": user_question,
    "retrieved_chunk_ids": [r.metadata["doc_id"] for r in results],
    "scores": [r.score for r in results],
    "timestamp": "...",
}
```

### Measure retrieval quality with RAGAS
```bash
pip install ragas
```
Key metrics: `context_precision`, `context_recall`, `faithfulness`, `answer_relevancy`

### Set up automated re-ingestion
- Run ingestion pipeline on a schedule (daily/weekly) to catch updated documents
- Track `last_modified` to only re-process changed docs

---

## 7. Security and Compliance (Relevant for E2E Group)

> These points are especially relevant given Finansinspektionen supervision and GDPR obligations.

- **Do not ingest documents containing customer PII** (personnummer, account numbers, credit decisions) into a shared vector store. Segregate by data classification.
- **Self-host embeddings and vector DB** for any content classified as confidential — data must not leave your infrastructure (relevant under GDPR Art. 44–49 for cross-border transfers).
- **Implement access control at the collection level** — different user roles should retrieve from different collections.
- **Audit log all queries** against the vector DB, especially if the underlying docs contain non-public financial information.
- **DORA (EU 2022/2554)**: treat the vector pipeline as a critical ICT dependency; document it, test resilience, and ensure backup/recovery of the vector index.
- If the vector DB feeds a **credit scoring or risk assessment** model, this likely qualifies as high-risk AI under EU AI Act Annex III §5 — requires CTO + compliance review before deployment.
