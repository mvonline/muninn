import hashlib
import logging
import re
from pathlib import Path
from typing import Iterator

import fitz  # PyMuPDF
import pdfplumber
from langchain.schema import Document

log = logging.getLogger(__name__)


class PDFLoader:
    """
    Loads PDF files into Documents — one Document per page.

    Uses PyMuPDF for text extraction and pdfplumber for table detection.
    Tables are converted to Markdown and appended to the page text so they
    survive chunking as structured content.
    """

    def load_file(self, path: str | Path) -> Iterator[Document]:
        path = Path(path)
        if not path.exists():
            raise FileNotFoundError(f"PDF not found: {path}")

        log.info("Loading PDF: %s", path.name)

        pdf_meta = _pdf_metadata(path)
        tables_by_page = _extract_tables(path)

        with fitz.open(str(path)) as doc:
            total_pages = len(doc)
            for page_num, page in enumerate(doc):
                text = _page_text(page)

                # Append any tables found on this page as markdown
                for md_table in tables_by_page.get(page_num, []):
                    text += f"\n\n{md_table}"

                text = _clean(text)
                if not text.strip():
                    continue

                yield Document(
                    page_content=text,
                    metadata={
                        "source": "pdf",
                        "doc_id": f"{path.stem}_p{page_num + 1}",
                        "file": path.name,
                        "file_path": str(path),
                        "page": page_num + 1,
                        "total_pages": total_pages,
                        "title": pdf_meta.get("title") or path.stem,
                        "author": pdf_meta.get("author", ""),
                        "created": pdf_meta.get("creationDate", ""),
                        "content_hash": hashlib.sha256(text.encode()).hexdigest(),
                    },
                )

    def load_directory(self, path: str | Path, recursive: bool = True) -> Iterator[Document]:
        path = Path(path)
        pattern = "**/*.pdf" if recursive else "*.pdf"
        pdfs = sorted(path.glob(pattern))
        if not pdfs:
            log.warning("No PDF files found in %s", path)
            return
        log.info("Found %d PDF file(s) in %s", len(pdfs), path)
        for pdf_path in pdfs:
            yield from self.load_file(pdf_path)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _page_text(page: fitz.Page) -> str:
    """Extract text preserving reading order; handle multi-column via blocks."""
    blocks = page.get_text("blocks", sort=True)  # sort=True: top-left reading order
    lines = []
    for block in blocks:
        if block[6] == 0:  # type 0 = text block (type 1 = image)
            lines.append(block[4].strip())
    return "\n\n".join(lines)


def _extract_tables(path: Path) -> dict[int, list[str]]:
    """
    Return a dict mapping 0-based page index → list of markdown table strings.
    Skips pages with no tables. Falls back gracefully if pdfplumber fails.
    """
    result: dict[int, list[str]] = {}
    try:
        with pdfplumber.open(str(path)) as pdf:
            for page_num, page in enumerate(pdf.pages):
                tables = page.extract_tables()
                if not tables:
                    continue
                md_tables = [_table_to_markdown(t) for t in tables if t]
                if md_tables:
                    result[page_num] = md_tables
    except Exception as exc:
        log.warning("pdfplumber failed for %s: %s — tables skipped", path.name, exc)
    return result


def _table_to_markdown(table: list[list]) -> str:
    if not table:
        return ""
    rows = [[str(cell or "").replace("\n", " ").strip() for cell in row] for row in table]
    header = rows[0]
    separator = ["---"] * len(header)
    body = rows[1:]
    lines = [
        "| " + " | ".join(header) + " |",
        "| " + " | ".join(separator) + " |",
    ] + ["| " + " | ".join(row) + " |" for row in body]
    return "\n".join(lines)


def _pdf_metadata(path: Path) -> dict:
    try:
        with fitz.open(str(path)) as doc:
            meta = doc.metadata or {}
            return {k: (v or "").strip() for k, v in meta.items()}
    except Exception:
        return {}


def _clean(text: str) -> str:
    # Rejoin words hyphenated across line breaks (common in PDFs)
    text = re.sub(r"-\n(\w)", r"\1", text)
    # Collapse runs of blank lines to at most two
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()
