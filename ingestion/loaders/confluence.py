import hashlib
import logging
from datetime import datetime, timezone
from typing import Iterator

import requests
from bs4 import BeautifulSoup
from langchain.schema import Document
from markdownify import markdownify

log = logging.getLogger(__name__)

_EXPAND = "body.storage,version,metadata.labels,ancestors,space"
_PAGE_SIZE = 50

# Confluence macro tags that add no semantic value — stripped before conversion
_NOISE_TAGS = {
    "ac:structured-macro",  # info/warning boxes raw markup
    "ac:parameter",
    "ac:plain-text-body",
}


class ConfluenceLoader:
    """
    Loads pages from one or more Confluence spaces via the REST API v1.

    Handles:
    - Pagination (50 pages per request)
    - Incremental sync via `since` datetime
    - HTML storage format → clean Markdown conversion
    - Rich metadata extraction (labels, breadcrumb, author, space)
    """

    def __init__(self, base_url: str, username: str, api_key: str):
        self._base = base_url.rstrip("/")
        self._session = requests.Session()
        self._session.auth = (username, api_key)
        self._session.headers.update({"Accept": "application/json"})

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def load_space(
        self,
        space_key: str,
        since: datetime | None = None,
    ) -> Iterator[Document]:
        """
        Yield Document objects for every current page in a Confluence space.

        Args:
            space_key: Confluence space key (e.g. "ENG").
            since:     Only return pages modified after this UTC datetime.
                       Pass None to load everything.
        """
        log.info("Loading space %s (since=%s)", space_key, since)
        yielded = 0
        skipped_unchanged = 0
        skipped_empty = 0

        for page in self._iter_pages(space_key):
            last_mod = _parse_iso(page["version"]["when"])

            if since and last_mod <= since:
                skipped_unchanged += 1
                continue

            doc = self._page_to_document(page)
            if doc is None:
                skipped_empty += 1
                continue

            yielded += 1
            yield doc

        log.info(
            "Space %s: %d yielded, %d unchanged, %d empty",
            space_key, yielded, skipped_unchanged, skipped_empty,
        )

    def load_page(self, page_id: str) -> Document | None:
        """Load a single page by its Confluence page ID."""
        resp = self._get(f"/wiki/rest/api/content/{page_id}", params={"expand": _EXPAND})
        return self._page_to_document(resp.json())

    def list_spaces(self) -> list[dict]:
        """Return all spaces visible to the configured credentials."""
        spaces = []
        start = 0
        while True:
            data = self._get(
                "/wiki/rest/api/space",
                params={"start": start, "limit": 50, "type": "global"},
            ).json()
            spaces.extend(data.get("results", []))
            if not data.get("_links", {}).get("next"):
                break
            start += 50
        return spaces

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _iter_pages(self, space_key: str) -> Iterator[dict]:
        start = 0
        while True:
            data = self._get(
                "/wiki/rest/api/content",
                params={
                    "spaceKey": space_key,
                    "expand": _EXPAND,
                    "start": start,
                    "limit": _PAGE_SIZE,
                    "type": "page",
                    "status": "current",
                },
            ).json()

            results = data.get("results", [])
            if not results:
                break

            yield from results

            if not data.get("_links", {}).get("next"):
                break
            start += _PAGE_SIZE

    def _page_to_document(self, page: dict) -> Document | None:
        raw_html = page.get("body", {}).get("storage", {}).get("value", "")
        text = _html_to_markdown(raw_html)
        if not text.strip():
            return None

        labels = [
            lbl["name"]
            for lbl in page.get("metadata", {}).get("labels", {}).get("results", [])
        ]
        ancestors = [a["title"] for a in page.get("ancestors", [])]
        web_path = page.get("_links", {}).get("webui", "")

        metadata = {
            "source": "confluence",
            "doc_id": page["id"],
            "title": page["title"],
            "url": f"{self._base}/wiki{web_path}",
            "space_key": page.get("space", {}).get("key", ""),
            "space_name": page.get("space", {}).get("name", ""),
            "last_modified": page["version"]["when"],
            "version": page["version"]["number"],
            "author": page["version"].get("by", {}).get("displayName", ""),
            "author_email": page["version"].get("by", {}).get("email", ""),
            "labels": labels,
            "breadcrumb": " > ".join(ancestors + [page["title"]]),
            "content_hash": hashlib.sha256(text.encode()).hexdigest(),
        }
        return Document(page_content=text, metadata=metadata)

    def _get(self, path: str, params: dict | None = None) -> requests.Response:
        url = f"{self._base}{path}"
        resp = self._session.get(url, params=params, timeout=30)
        if resp.status_code == 401:
            raise PermissionError("Confluence credentials rejected (401). Check username and API key.")
        if resp.status_code == 403:
            raise PermissionError(f"Access denied to {url} (403). Check space permissions.")
        resp.raise_for_status()
        return resp


# ------------------------------------------------------------------
# HTML → Markdown conversion
# ------------------------------------------------------------------

def _html_to_markdown(html: str) -> str:
    """
    Convert Confluence storage format HTML to clean Markdown.

    Steps:
    1. Strip Confluence-specific macro tags that add no text value.
    2. Convert HTML tables, headings, lists via markdownify.
    3. Collapse excessive blank lines.
    """
    if not html:
        return ""

    soup = BeautifulSoup(html, "html.parser")

    # Remove script/style noise
    for tag in soup(["script", "style"]):
        tag.decompose()

    # Remove Confluence macro tags (keep their inner text where meaningful)
    for tag_name in _NOISE_TAGS:
        for tag in soup.find_all(tag_name):
            tag.unwrap()

    # markdownify: keep tables as GFM markdown, headings, code blocks
    md = markdownify(
        str(soup),
        heading_style="ATX",
        bullets="-",
        code_language_callback=lambda el: el.get("class", [""])[0].replace("language-", "") if el.get("class") else "",
    )

    # Collapse 3+ consecutive blank lines to 2
    import re
    md = re.sub(r"\n{3,}", "\n\n", md)

    return md.strip()


def _parse_iso(ts: str) -> datetime:
    """Parse Confluence ISO timestamp to UTC-aware datetime."""
    return datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(timezone.utc)
