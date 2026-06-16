import asyncio
import hashlib
import logging
import re
from urllib.parse import urljoin, urlparse

from crawl4ai import AsyncWebCrawler, BrowserConfig, CrawlerRunConfig, CacheMode
from langchain.schema import Document

log = logging.getLogger(__name__)


class WebLoader:
    """
    Crawls one or more URLs using Crawl4AI (headless Chromium).

    Supports two modes:
    - Single page: load exactly the given URL.
    - Site crawl: follow internal links up to `max_pages` depth.

    Returns Documents with clean Markdown content extracted from the HTML.
    """

    def __init__(self, headless: bool = True):
        self._browser_cfg = BrowserConfig(headless=headless, verbose=False)

    def load_url(self, url: str) -> Document | None:
        """Load a single URL synchronously."""
        results = asyncio.run(self._crawl([url]))
        return results[0] if results else None

    def load_urls(self, urls: list[str]) -> list[Document]:
        """Load multiple URLs concurrently."""
        return asyncio.run(self._crawl(urls))

    def crawl_site(self, start_url: str, max_pages: int = 50) -> list[Document]:
        """
        Crawl a site starting from `start_url`, following internal links.
        Stays within the same domain. Stops at `max_pages`.
        """
        return asyncio.run(self._crawl_site(start_url, max_pages))

    # ------------------------------------------------------------------
    # Async internals
    # ------------------------------------------------------------------

    async def _crawl(self, urls: list[str]) -> list[Document]:
        run_cfg = CrawlerRunConfig(cache_mode=CacheMode.BYPASS)
        docs = []
        async with AsyncWebCrawler(config=self._browser_cfg) as crawler:
            for url in urls:
                try:
                    result = await crawler.arun(url=url, config=run_cfg)
                    doc = _result_to_document(result, url)
                    if doc:
                        docs.append(doc)
                except Exception as exc:
                    log.warning("Failed to crawl %s: %s", url, exc)
        return docs

    async def _crawl_site(self, start_url: str, max_pages: int) -> list[Document]:
        domain = urlparse(start_url).netloc
        visited: set[str] = set()
        queue: list[str] = [start_url]
        docs: list[Document] = []

        run_cfg = CrawlerRunConfig(cache_mode=CacheMode.BYPASS)

        async with AsyncWebCrawler(config=self._browser_cfg) as crawler:
            while queue and len(visited) < max_pages:
                url = queue.pop(0)
                if url in visited:
                    continue
                visited.add(url)

                try:
                    result = await crawler.arun(url=url, config=run_cfg)
                except Exception as exc:
                    log.warning("Failed to crawl %s: %s", url, exc)
                    continue

                doc = _result_to_document(result, url)
                if doc:
                    docs.append(doc)

                # Enqueue internal links
                for link in (result.links or {}).get("internal", []):
                    href = link.get("href", "")
                    absolute = _absolute_url(href, start_url)
                    if (
                        absolute
                        and urlparse(absolute).netloc == domain
                        and absolute not in visited
                        and absolute not in queue
                    ):
                        queue.append(absolute)

                log.info("Crawled %d/%d pages — queue: %d", len(visited), max_pages, len(queue))

        return docs


# ------------------------------------------------------------------
# Helpers
# ------------------------------------------------------------------

def _result_to_document(result, url: str) -> Document | None:
    if not result.success:
        log.warning("Crawl failed for %s: %s", url, result.error_message)
        return None

    text = result.markdown or ""
    text = _clean(text)
    if not text.strip():
        return None

    title = ""
    if result.metadata:
        title = result.metadata.get("title", "") or result.metadata.get("og:title", "")

    return Document(
        page_content=text,
        metadata={
            "source": "web",
            "doc_id": hashlib.sha256(url.encode()).hexdigest()[:16],
            "url": url,
            "title": title.strip(),
            "domain": urlparse(url).netloc,
            "content_hash": hashlib.sha256(text.encode()).hexdigest(),
        },
    )


def _clean(text: str) -> str:
    # Remove markdown image syntax — images have no value in text retrieval
    text = re.sub(r"!\[.*?\]\(.*?\)", "", text)
    # Collapse excessive blank lines
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _absolute_url(href: str, base: str) -> str | None:
    if not href or href.startswith(("mailto:", "tel:", "javascript:", "#")):
        return None
    try:
        return urljoin(base, href).split("#")[0]  # strip fragment
    except Exception:
        return None
