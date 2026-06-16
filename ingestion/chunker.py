import hashlib
import logging
import uuid
from langchain.schema import Document
from langchain.text_splitter import (
    MarkdownHeaderTextSplitter,
    RecursiveCharacterTextSplitter,
)
from config import cfg

log = logging.getLogger(__name__)

_HEADERS = [("#", "h1"), ("##", "h2"), ("###", "h3"), ("####", "h4")]


def chunk_documents(docs: list[Document]) -> list[Document]:
    """
    Chunk a list of Documents using a source-aware strategy.

    Confluence: split by headings first, then by character limit.
    PDF: group all pages of the same file, then split across page boundaries.
    Others: split by character limit only.
    """
    chunks = []
    pdf_pages: dict[str, list[Document]] = {}

    for doc in docs:
        source = doc.metadata.get("source", "")
        if source in ("confluence", "docx"):
            chunks.extend(_chunk_confluence(doc))
        elif source == "pdf":
            key = doc.metadata.get("file_path", doc.metadata.get("file", "unknown"))
            pdf_pages.setdefault(key, []).append(doc)
        elif source == "github":
            chunks.extend(_chunk_code(doc))
        else:
            chunks.extend(_chunk_generic(doc))

    for pages in pdf_pages.values():
        chunks.extend(_chunk_pdf(pages))

    log.debug("Produced %d chunks from %d documents", len(chunks), len(docs))
    return chunks


def _chunk_confluence(doc: Document) -> list[Document]:
    """
    Split a Confluence page by heading hierarchy first, then by character size.

    This preserves section context in metadata (h1/h2/h3 headings) so that
    retrieval results know which section a chunk belongs to.
    """
    header_splitter = MarkdownHeaderTextSplitter(
        headers_to_split_on=_HEADERS,
        strip_headers=False,  # keep heading in chunk text for context
    )
    sections = header_splitter.split_text(doc.page_content)

    char_splitter = _make_char_splitter()
    chunks = []

    for section in sections:
        # Merge parent doc metadata with heading-derived section metadata
        merged_meta = {**doc.metadata, **section.metadata}

        # Build a context prefix so standalone chunks still carry their location
        heading_path = _heading_path(section.metadata)
        if heading_path:
            prefixed_text = f"[{doc.metadata.get('breadcrumb', doc.metadata.get('title', ''))} > {heading_path}]\n\n{section.page_content}"
        else:
            prefixed_text = f"[{doc.metadata.get('breadcrumb', doc.metadata.get('title', ''))}]\n\n{section.page_content}"

        sub_chunks = char_splitter.create_documents(
            texts=[prefixed_text],
            metadatas=[merged_meta],
        )
        for chunk in sub_chunks:
            chunk.metadata["chunk_hash"] = _hash(chunk.page_content)
        chunks.extend(sub_chunks)

    return chunks


def _chunk_pdf(pages: list[Document]) -> list[Document]:
    """
    Concatenate all pages of a PDF with [Page N] markers, then split.

    Grouping before splitting avoids chunk boundaries coinciding with page
    boundaries, which would cut sentences in half.
    """
    pages = sorted(pages, key=lambda d: d.metadata.get("page", 0))
    base_meta = {
        k: v for k, v in pages[0].metadata.items()
        if k not in ("page", "doc_id", "content_hash")
    }

    segments = [f"[Page {p.metadata['page']}]\n{p.page_content}" for p in pages]
    full_text = "\n\n".join(segments)

    splitter = _make_char_splitter()
    chunks = splitter.create_documents(texts=[full_text], metadatas=[base_meta])
    for chunk in chunks:
        chunk.metadata["chunk_hash"] = _hash(chunk.page_content)
    return chunks


def _chunk_code(doc: Document) -> list[Document]:
    from langchain.text_splitter import Language

    _ext_to_lang: dict[str, Language] = {
        "py": Language.PYTHON, "js": Language.JS, "jsx": Language.JS,
        "ts": Language.TS, "tsx": Language.TS, "java": Language.JAVA,
        "go": Language.GO, "rb": Language.RUBY, "rs": Language.RUST,
        "c": Language.C, "cpp": Language.CPP, "h": Language.CPP,
        "cs": Language.CSHARP, "kt": Language.KOTLIN, "scala": Language.SCALA,
        "swift": Language.SWIFT, "php": Language.PHP,
        "md": Language.MARKDOWN, "mdx": Language.MARKDOWN,
        "html": Language.HTML, "htm": Language.HTML,
    }
    lang_key = doc.metadata.get("language", "")
    language = _ext_to_lang.get(lang_key)

    if language:
        splitter = RecursiveCharacterTextSplitter.from_language(
            language=language,
            chunk_size=cfg.CHUNK_SIZE,
            chunk_overlap=cfg.CHUNK_OVERLAP,
        )
    else:
        splitter = _make_char_splitter()

    chunks = splitter.split_documents([doc])
    for chunk in chunks:
        chunk.metadata["chunk_hash"] = _hash(chunk.page_content)
    return chunks


def _chunk_generic(doc: Document) -> list[Document]:
    splitter = _make_char_splitter()
    chunks = splitter.split_documents([doc])
    for chunk in chunks:
        chunk.metadata["chunk_hash"] = _hash(chunk.page_content)
    return chunks


def _make_char_splitter() -> RecursiveCharacterTextSplitter:
    return RecursiveCharacterTextSplitter(
        chunk_size=cfg.CHUNK_SIZE,
        chunk_overlap=cfg.CHUNK_OVERLAP,
        separators=["\n\n", "\n", ". ", " ", ""],
    )


def _heading_path(section_meta: dict) -> str:
    parts = []
    for key in ("h1", "h2", "h3", "h4"):
        if key in section_meta:
            parts.append(section_meta[key])
    return " > ".join(parts)


def _hash(text: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_DNS, text))
