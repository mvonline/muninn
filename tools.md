# Tool Recommendations

## 1. Orchestration Framework

### LangChain (Recommended for most teams)
- **Why**: Widest loader ecosystem, well-documented, integrates with every vector DB
- **Install**: `pip install langchain langchain-community`
- **Best for**: Rapid prototyping, heterogeneous sources

### LlamaIndex
- **Why**: Better structured-document handling (tables, hierarchical docs), strong PDF support
- **Install**: `pip install llama-index`
- **Best for**: Knowledge bases with rich document structure

### Haystack
- **Why**: Production-grade pipelines, built-in evaluation framework
- **Best for**: Teams needing a full MLOps-ready pipeline from day one

> **Recommendation**: Start with **LangChain + LlamaIndex** together — LangChain for loaders and retrieval, LlamaIndex for PDF/DOCX parsing where structure matters.

---

## 2. Document Loaders by Source

### Confluence
```python
# Option A: LangChain built-in
from langchain_community.document_loaders import ConfluenceLoader
loader = ConfluenceLoader(
    url="https://yourcompany.atlassian.net/wiki",
    username="email@example.com",
    api_key="YOUR_API_KEY",
    space_key="MYSPACE",
)

# Option B: Direct REST API (more control over metadata)
# GET /wiki/rest/api/content?spaceKey=MYSPACE&expand=body.storage
```

### Websites / Web Pages
```python
# Crawl4AI — best for crawling entire sites with JS rendering
# pip install crawl4ai
from crawl4ai import AsyncWebCrawler

# LangChain for single pages
from langchain_community.document_loaders import WebBaseLoader
loader = WebBaseLoader("https://example.com/docs")
```

**Crawl4AI** is preferred over Scrapy/BeautifulSoup for modern JS-heavy sites.

### PDFs
```python
# Option A: PyMuPDF (fastest, preserves layout)
# pip install pymupdf
import fitz  # PyMuPDF
doc = fitz.open("file.pdf")

# Option B: pdfplumber (best for tables in PDFs)
# pip install pdfplumber
import pdfplumber

# Option C: Unstructured (handles scanned PDFs via OCR)
# pip install unstructured[pdf]
from langchain_community.document_loaders import UnstructuredPDFLoader
```

> **Recommendation**: Use **PyMuPDF** for text PDFs, **pdfplumber** if PDFs contain tables, **Unstructured** for scanned/image PDFs.

### DOCX
```python
from langchain_community.document_loaders import Docx2txtLoader
# or
from langchain_community.document_loaders import UnstructuredWordDocumentLoader
```

---

## 3. Text Splitters / Chunking

| Splitter | Best For |
|----------|----------|
| `RecursiveCharacterTextSplitter` | General text — **default choice** |
| `MarkdownHeaderTextSplitter` | Markdown / Confluence (preserves headings) |
| `HTMLHeaderTextSplitter` | HTML pages |
| `SemanticChunker` (LangChain) | Semantically coherent splits |
| `SentenceSplitter` (LlamaIndex) | Sentence-aware splits for QA |

```python
from langchain.text_splitter import RecursiveCharacterTextSplitter

splitter = RecursiveCharacterTextSplitter(
    chunk_size=512,
    chunk_overlap=64,
    separators=["\n\n", "\n", ". ", " ", ""],
)
```

---

## 4. Embedding Models

### Cloud
| Model | Provider | Dimensions | Notes |
|-------|----------|-----------|-------|
| `text-embedding-3-small` | OpenAI | 1536 | Best price/quality ratio |
| `text-embedding-3-large` | OpenAI | 3072 | Highest quality |
| `embed-english-v3.0` | Cohere | 1024 | Strong multilingual |

### Self-hosted (no data leaves your infra)
| Model | Dimensions | Notes |
|-------|-----------|-------|
| `BAAI/bge-m3` | 1024 | Multilingual, strong Swedish support |
| `intfloat/multilingual-e5-large` | 1024 | Good multilingual baseline |
| `sentence-transformers/all-MiniLM-L6-v2` | 384 | Fast, good for prototyping |

> **Recommendation for E2E Group**: Given regulated financial data, prefer **self-hosted** (`bge-m3` or `multilingual-e5-large`) so documents never leave your infrastructure. Use OpenAI embeddings only for non-sensitive content.

```python
# Self-hosted via HuggingFace
from langchain_huggingface import HuggingFaceEmbeddings
embeddings = HuggingFaceEmbeddings(model_name="BAAI/bge-m3")
```

---

## 5. Vector Databases

### Managed / Cloud
| DB | Strengths | Notes |
|----|-----------|-------|
| **Pinecone** | Easiest managed, serverless tier | Good for quick start |
| **Weaviate Cloud** | Hybrid search built-in | Strong multi-tenant |
| **Qdrant Cloud** | High performance, Rust-based | Free tier available |

### Self-hosted (recommended for regulated data)
| DB | Strengths | Notes |
|----|-----------|-------|
| **Qdrant** | Best performance, Docker-native | **Top recommendation** |
| **Weaviate** | GraphQL API, built-in BM25 hybrid | Feature-rich |
| **Chroma** | Simplest to run locally | Good for development |
| **pgvector** | Stays in your Postgres | Good if already on Postgres |
| **Milvus** | Enterprise scale, Kubernetes-native | Complex setup |

```bash
# Qdrant via Docker
docker run -p 6333:6333 -v $(pwd)/qdrant_storage:/qdrant/storage qdrant/qdrant

# Chroma for local dev
pip install chromadb
```

> **Recommendation**: **Qdrant** self-hosted for production (GDPR-friendly, excellent performance, supports hybrid search). **Chroma** for local development.

---

## 6. Reranking (Optional but High-Impact)

Add a reranker after initial vector retrieval to improve answer quality significantly:

```python
# Cohere Rerank
from langchain.retrievers import ContextualCompressionRetriever
from langchain_cohere import CohereRerank

reranker = CohereRerank(model="rerank-multilingual-v3.0")
```

Or self-hosted: `cross-encoder/ms-marco-MiniLM-L-6-v2`

---

## 7. Full Stack Summary

| Layer | Development | Production |
|-------|-------------|-----------|
| Orchestration | LangChain | LangChain + LlamaIndex |
| PDF parsing | PyMuPDF | PyMuPDF + pdfplumber |
| Web crawling | WebBaseLoader | Crawl4AI |
| Embeddings | `all-MiniLM-L6-v2` | `BAAI/bge-m3` (self-hosted) |
| Vector DB | Chroma (local) | Qdrant (Docker) |
| Reranking | — | Cohere Rerank or cross-encoder |
