"""
Usage (inside the pipeline container):

  python query.py "how do we handle authentication?"
  python query.py "deployment process" --k 10
  python query.py "api keys" --source confluence
"""
import argparse
import sys

from storage.vector_store import wait_for_qdrant, get_vector_store


def main():
    parser = argparse.ArgumentParser(description="Query the vector knowledge base")
    parser.add_argument("query", help="Search query")
    parser.add_argument("--k", type=int, default=5, help="Number of results (default: 5)")
    parser.add_argument("--source", help="Filter by source type, e.g. confluence")
    args = parser.parse_args()

    wait_for_qdrant()
    vs = get_vector_store()

    filter_kwargs = {}
    if args.source:
        filter_kwargs["filter"] = {"source": args.source}

    results = vs.similarity_search(args.query, k=args.k, **filter_kwargs)

    if not results:
        print("No results found.")
        sys.exit(0)

    for i, r in enumerate(results, 1):
        m = r.metadata
        print(f"\n{'='*60}")
        print(f"[{i}] {m.get('title', 'untitled')}")
        print(f"    {m.get('breadcrumb', '')}")
        print(f"    {m.get('url', '')}")
        print(f"    last modified: {m.get('last_modified', '')}")
        print(f"{'-'*60}")
        print(r.page_content[:500])
        if len(r.page_content) > 500:
            print("...")


if __name__ == "__main__":
    main()
