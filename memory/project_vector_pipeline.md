---
name: project-vector-pipeline
description: User is building a document vectorization pipeline for RAG — ingesting Confluence, PDFs, DOCX, websites into a vector DB to feed an AI model
metadata:
  type: project
---

User is building a RAG/vector knowledge base pipeline at `/home/masoud/personal-project/vector`.

Sources: Confluence pages, websites, PDFs, DOCX files, and others.

**Why:** To feed an AI model with company knowledge across heterogeneous document types.

**How to apply:** When helping with this project, reference the four docs created:
- `README.md` — architecture overview
- `tools.md` — tool recommendations (Qdrant, bge-m3, LangChain, Crawl4AI)
- `best-practices.md` — chunking, embedding, retrieval, compliance notes
- `implementation-plan.md` — phased build plan with scaffolding code

Recommended stack: LangChain + LlamaIndex orchestration, PyMuPDF for PDFs, Crawl4AI for web, BAAI/bge-m3 self-hosted embeddings (GDPR consideration), Qdrant self-hosted vector DB, RAGAS for eval.

Security/compliance note flagged: self-host embeddings and vector DB given E2E Group's regulated fintech context (GDPR, Finansinspektionen). Segregate PII documents.
