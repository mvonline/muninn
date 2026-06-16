"""
Usage (inside the pipeline container):

  python main.py confluence               # incremental Confluence sync
  python main.py confluence --full        # full Confluence reload
  python main.py confluence --list-spaces # list available spaces

  python main.py pdf /data/report.pdf     # single PDF
  python main.py pdf /data/               # all PDFs in directory

  python main.py docx /data/manual.docx   # single DOCX
  python main.py docx /data/              # all DOCX files in directory

  python main.py web https://example.com                        # single page
  python main.py web https://docs.example.com --crawl           # crawl entire site
  python main.py web https://a.com https://b.com --crawl --max-pages 100

  python main.py github https://github.com/org/repo             # default branch (main)
  python main.py github https://github.com/org/repo --branch dev
"""
import argparse
import logging
import sys

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    datefmt="%Y-%m-%dT%H:%M:%S",
)
log = logging.getLogger(__name__)


def main():
    parser = argparse.ArgumentParser(description="Vector knowledge base ingestion")
    sub = parser.add_subparsers(dest="source", required=True)

    cf = sub.add_parser("confluence", help="Ingest Confluence spaces")
    cf.add_argument("--full", action="store_true", help="Full reload, ignore incremental state")
    cf.add_argument("--list-spaces", action="store_true", help="Print available spaces and exit")

    pf = sub.add_parser("pdf", help="Ingest a PDF file or directory of PDFs")
    pf.add_argument("path", help="Path to a .pdf file or directory")

    dx = sub.add_parser("docx", help="Ingest a DOCX file or directory of DOCX files")
    dx.add_argument("path", help="Path to a .docx file or directory")

    wb = sub.add_parser("web", help="Ingest one or more web URLs")
    wb.add_argument("urls", nargs="+", help="One or more URLs to ingest")
    wb.add_argument("--crawl", action="store_true", help="Follow internal links (site crawl)")
    wb.add_argument("--max-pages", type=int, default=50, help="Max pages per URL when crawling (default: 50)")

    gh = sub.add_parser("github", help="Ingest a GitHub repository")
    gh.add_argument("url", help="HTTPS URL of the repository")
    gh.add_argument("--branch", default="main", help="Branch to clone (default: main)")

    args = parser.parse_args()

    from storage.vector_store import wait_for_qdrant
    wait_for_qdrant()

    if args.source == "confluence":
        from config import cfg
        from ingestion.loaders.confluence import ConfluenceLoader

        if args.list_spaces:
            loader = ConfluenceLoader(cfg.CONFLUENCE_URL, cfg.CONFLUENCE_USERNAME, cfg.CONFLUENCE_API_KEY)
            spaces = loader.list_spaces()
            print(f"\n{'Key':<15} {'Name'}")
            print("-" * 50)
            for s in spaces:
                print(f"{s['key']:<15} {s['name']}")
            sys.exit(0)

        from ingestion.pipeline import run_confluence
        run_confluence(full=args.full)

    elif args.source == "pdf":
        from ingestion.pipeline import run_pdf
        run_pdf(args.path)

    elif args.source == "docx":
        from ingestion.pipeline import run_docx
        run_docx(args.path)

    elif args.source == "web":
        from ingestion.pipeline import run_web
        run_web(args.urls, crawl=args.crawl, max_pages=args.max_pages)

    elif args.source == "github":
        from ingestion.pipeline import run_github
        run_github(args.url, branch=args.branch)


if __name__ == "__main__":
    main()
