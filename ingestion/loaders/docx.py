import hashlib
import logging
from pathlib import Path
from typing import Iterator

from docx import Document as DocxDocument
from docx.oxml.ns import qn
from docx.table import Table as DocxTable
from docx.text.paragraph import Paragraph as DocxParagraph
from langchain.schema import Document

log = logging.getLogger(__name__)

_HEADING_MAP = {
    "Heading 1": "#",
    "Heading 2": "##",
    "Heading 3": "###",
    "Heading 4": "####",
    "Heading 5": "#####",
    "Title": "#",
    "Subtitle": "##",
}
_LIST_BULLET_STYLES = {"List Bullet", "List Bullet 2", "List Bullet 3", "List Bullet 4"}
_LIST_NUMBER_STYLES = {"List Number", "List Number 2", "List Number 3"}
_CODE_STYLES = {"Code", "Code Block", "Preformatted Text"}


class DocxLoader:
    """
    Loads DOCX files into Documents.

    Converts the document to Markdown preserving headings, lists, and tables
    so the heading-aware chunker can split it by section — same strategy as
    Confluence pages.
    """

    def load_file(self, path: str | Path) -> Document | None:
        path = Path(path)
        if not path.exists():
            raise FileNotFoundError(f"DOCX not found: {path}")

        log.info("Loading DOCX: %s", path.name)
        doc = DocxDocument(str(path))

        markdown = _to_markdown(doc)
        if not markdown.strip():
            log.warning("No content extracted from %s", path.name)
            return None

        props = doc.core_properties
        return Document(
            page_content=markdown,
            metadata={
                "source": "docx",
                "doc_id": path.stem,
                "file": path.name,
                "file_path": str(path),
                "title": (props.title or path.stem).strip(),
                "author": (props.author or "").strip(),
                "created": str(props.created or ""),
                "last_modified": str(props.modified or ""),
                "content_hash": hashlib.sha256(markdown.encode()).hexdigest(),
            },
        )

    def load_directory(self, path: str | Path, recursive: bool = True) -> Iterator[Document]:
        path = Path(path)
        pattern = "**/*.docx" if recursive else "*.docx"
        files = sorted(path.glob(pattern))
        if not files:
            log.warning("No DOCX files found in %s", path)
            return
        log.info("Found %d DOCX file(s) in %s", len(files), path)
        for f in files:
            doc = self.load_file(f)
            if doc:
                yield doc


# ---------------------------------------------------------------------------
# DOCX → Markdown conversion
# ---------------------------------------------------------------------------

def _to_markdown(doc: DocxDocument) -> str:
    """
    Convert a DOCX document to Markdown, iterating paragraphs and tables
    in document order.

    python-docx exposes doc.paragraphs and doc.tables separately; to preserve
    order we iterate the raw XML body children and dispatch on element type.
    """
    lines: list[str] = []

    for element in doc.element.body.iterchildren():
        tag = element.tag.split("}")[-1]

        if tag == "p":
            para = DocxParagraph(element, doc)
            md = _para_to_md(para)
            if md:
                lines.append(md)

        elif tag == "tbl":
            table = DocxTable(element, doc)
            md = _table_to_md(table)
            if md:
                lines.append(md)

    return "\n\n".join(lines)


def _para_to_md(para: DocxParagraph) -> str:
    text = _para_text(para).strip()
    if not text:
        return ""

    style = para.style.name

    if style in _HEADING_MAP:
        return f"{_HEADING_MAP[style]} {text}"

    if style in _LIST_BULLET_STYLES:
        level = int(style[-1]) - 1 if style[-1].isdigit() else 0
        return "  " * level + f"- {text}"

    if style in _LIST_NUMBER_STYLES:
        level = int(style[-1]) - 1 if style[-1].isdigit() else 0
        return "  " * level + f"1. {text}"

    if style in _CODE_STYLES:
        return f"```\n{text}\n```"

    return text


def _para_text(para: DocxParagraph) -> str:
    """Extract text with inline formatting preserved for bold/italic."""
    parts = []
    for run in para.runs:
        t = run.text
        if not t:
            continue
        if run.bold and run.italic:
            t = f"***{t}***"
        elif run.bold:
            t = f"**{t}**"
        elif run.italic:
            t = f"*{t}*"
        parts.append(t)
    return "".join(parts)


def _table_to_md(table: DocxTable) -> str:
    rows = []
    for row in table.rows:
        cells = [cell.text.replace("\n", " ").strip() for cell in row.cells]
        rows.append(cells)

    if not rows:
        return ""

    # Deduplicate merged cells (python-docx repeats cell text for merged cells)
    seen: set[tuple] = set()
    unique_rows = []
    for row in rows:
        key = tuple(row)
        if key not in seen:
            seen.add(key)
            unique_rows.append(row)

    header = unique_rows[0]
    separator = ["---"] * len(header)
    lines = (
        ["| " + " | ".join(header) + " |"]
        + ["| " + " | ".join(separator) + " |"]
        + ["| " + " | ".join(row) + " |" for row in unique_rows[1:]]
    )
    return "\n".join(lines)
