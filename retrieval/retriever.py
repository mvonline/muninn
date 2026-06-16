from functools import lru_cache

from langchain.schema import BaseRetriever, Document
from langchain_qdrant import QdrantVectorStore
from qdrant_client.models import Filter, FieldCondition, MatchValue

from storage.vector_store import get_vector_store


def get_retriever(k: int = 5, source: str | None = None) -> BaseRetriever:
    """
    Return a LangChain retriever backed by Qdrant.

    Args:
        k:      Number of results to return.
        source: Optional filter — "confluence", "pdf", "docx", or "web".
    """
    vs = get_vector_store()
    search_kwargs: dict = {"k": k}

    if source:
        search_kwargs["filter"] = Filter(
            must=[FieldCondition(key="metadata.source", match=MatchValue(value=source))]
        )

    return vs.as_retriever(search_type="similarity", search_kwargs=search_kwargs)


def retrieve(
    query: str,
    k: int = 5,
    source: str | None = None,
) -> list[dict]:
    """
    Search the vector store and return structured results.

    Returns a list of dicts with keys: text, score, title, url, source, breadcrumb.
    """
    vs = get_vector_store()

    filter_arg = None
    if source:
        filter_arg = Filter(
            must=[FieldCondition(key="metadata.source", match=MatchValue(value=source))]
        )

    results: list[tuple[Document, float]] = vs.similarity_search_with_score(
        query, k=k, filter=filter_arg
    )

    return [
        {
            "text": doc.page_content,
            "score": round(score, 4),
            "title": doc.metadata.get("title", ""),
            "url": doc.metadata.get("url", ""),
            "source": doc.metadata.get("source", ""),
            "breadcrumb": doc.metadata.get("breadcrumb", ""),
            "file": doc.metadata.get("file", ""),
            "page": doc.metadata.get("page", ""),
        }
        for doc, score in results
    ]
