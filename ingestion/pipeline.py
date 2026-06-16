import logging
from pathlib import Path

from config import cfg
from ingestion.loaders.confluence import ConfluenceLoader
from ingestion.loaders.pdf import PDFLoader
from ingestion.loaders.docx import DocxLoader
from ingestion.loaders.web import WebLoader
from ingestion.chunker import chunk_documents
from ingestion.state import get_last_run, record_run
from storage.vector_store import upsert

log = logging.getLogger(__name__)


def run_confluence(full: bool = False) -> None:
    """
    Ingest all configured Confluence spaces into the vector store.

    Args:
        full: If True, ignore incremental state and reload all pages.
    """
    if not cfg.CONFLUENCE_URL:
        raise RuntimeError("CONFLUENCE_URL is not set in environment.")
    if not cfg.CONFLUENCE_API_KEY:
        raise RuntimeError("CONFLUENCE_API_KEY is not set in environment.")
    if not cfg.CONFLUENCE_SPACE_KEYS:
        raise RuntimeError("CONFLUENCE_SPACE_KEYS is not set (comma-separated list).")

    loader = ConfluenceLoader(
        base_url=cfg.CONFLUENCE_URL,
        username=cfg.CONFLUENCE_USERNAME,
        api_key=cfg.CONFLUENCE_API_KEY,
    )

    for space_key in cfg.CONFLUENCE_SPACE_KEYS:
        since = None if full else get_last_run(space_key)
        log.info(
            "Ingesting space=%s | mode=%s | since=%s",
            space_key,
            "full" if full else "incremental",
            since,
        )

        docs = list(loader.load_space(space_key, since=since))
        if not docs:
            log.info("No new or updated pages in space %s.", space_key)
            record_run(space_key)
            continue

        log.info("Loaded %d pages from space %s", len(docs), space_key)

        chunks = chunk_documents(docs)
        log.info("Produced %d chunks", len(chunks))

        upsert(chunks)
        record_run(space_key)
        log.info("Space %s ingestion complete.", space_key)


def run_pdf(path: str) -> None:
    """
    Ingest a single PDF file or a directory of PDFs.

    Args:
        path: Path to a .pdf file or a directory containing .pdf files.
    """
    p = Path(path)
    loader = PDFLoader()

    if p.is_file():
        docs = list(loader.load_file(p))
    elif p.is_dir():
        docs = list(loader.load_directory(p))
    else:
        raise FileNotFoundError(f"Path not found: {path}")

    if not docs:
        log.info("No content extracted from %s", path)
        return

    log.info("Loaded %d page(s) from %s", len(docs), path)
    chunks = chunk_documents(docs)
    log.info("Produced %d chunks", len(chunks))
    upsert(chunks)
    log.info("PDF ingestion complete.")


def run_docx(path: str) -> None:
    """
    Ingest a single DOCX file or a directory of DOCX files.

    Args:
        path: Path to a .docx file or a directory containing .docx files.
    """
    p = Path(path)
    loader = DocxLoader()

    if p.is_file():
        docs = [d for d in [loader.load_file(p)] if d]
    elif p.is_dir():
        docs = list(loader.load_directory(p))
    else:
        raise FileNotFoundError(f"Path not found: {path}")

    if not docs:
        log.info("No content extracted from %s", path)
        return

    log.info("Loaded %d DOCX file(s) from %s", len(docs), path)
    chunks = chunk_documents(docs)
    log.info("Produced %d chunks", len(chunks))
    upsert(chunks)
    log.info("DOCX ingestion complete.")


def run_github(repo_url: str, branch: str = "main") -> None:
    """
    Clone a GitHub repository and ingest all code and documentation files.

    Args:
        repo_url: HTTPS URL of the repository (e.g. https://github.com/org/repo).
        branch:   Branch to clone (default: main).
    """
    from ingestion.loaders.github import GitHubLoader

    token = cfg.GITHUB_TOKEN
    loader = GitHubLoader(token=token)

    docs = loader.load_repo(repo_url, branch=branch)
    if not docs:
        log.info("No content extracted from %s", repo_url)
        return

    log.info("Loaded %d chunks from %s", len(docs), repo_url)
    upsert(docs)
    log.info("GitHub ingestion complete.")


def run_web(urls: list[str], crawl: bool = False, max_pages: int = 50) -> None:
    """
    Ingest one or more URLs into the vector store.

    Args:
        urls:      List of URLs to load or use as crawl starting points.
        crawl:     If True, follow internal links up to max_pages per URL.
        max_pages: Maximum pages to crawl per starting URL (only if crawl=True).
    """
    loader = WebLoader()
    all_docs = []

    for url in urls:
        if crawl:
            log.info("Crawling site: %s (max_pages=%d)", url, max_pages)
            docs = loader.crawl_site(url, max_pages=max_pages)
        else:
            log.info("Loading URL: %s", url)
            doc = loader.load_url(url)
            docs = [doc] if doc else []

        log.info("Got %d page(s) from %s", len(docs), url)
        all_docs.extend(docs)

    if not all_docs:
        log.info("No content extracted.")
        return

    chunks = chunk_documents(all_docs)
    log.info("Produced %d chunks", len(chunks))
    upsert(chunks)
    log.info("Web ingestion complete.")
