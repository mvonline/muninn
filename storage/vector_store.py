import logging
import time
from functools import lru_cache

from langchain.schema import Document
from langchain_qdrant import QdrantVectorStore
from qdrant_client import QdrantClient
from qdrant_client.models import Distance, VectorParams, Filter, FieldCondition, MatchValue, FilterSelector

from config import cfg
from embedding.embedder import get_embedder

log = logging.getLogger(__name__)

# bge-m3 output dimension
_VECTOR_SIZE = 1024


def wait_for_qdrant(timeout: int = 60) -> None:
    """Block until Qdrant is reachable, up to `timeout` seconds."""
    deadline = time.time() + timeout
    attempt = 0
    while time.time() < deadline:
        try:
            QdrantClient(url=cfg.QDRANT_URL).get_collections()
            log.info("Qdrant is ready.")
            return
        except Exception:
            attempt += 1
            wait = min(2 ** attempt, 10)
            log.info("Waiting for Qdrant... (retry %d, next in %ds)", attempt, wait)
            time.sleep(wait)
    raise RuntimeError(f"Qdrant at {cfg.QDRANT_URL} did not become ready within {timeout}s")


@lru_cache(maxsize=1)
def get_client() -> QdrantClient:
    return QdrantClient(url=cfg.QDRANT_URL)


def ensure_collection(client: QdrantClient | None = None) -> None:
    client = client or get_client()
    existing = {c.name for c in client.get_collections().collections}
    if cfg.QDRANT_COLLECTION not in existing:
        log.info("Creating Qdrant collection: %s", cfg.QDRANT_COLLECTION)
        client.create_collection(
            collection_name=cfg.QDRANT_COLLECTION,
            vectors_config=VectorParams(size=_VECTOR_SIZE, distance=Distance.COSINE),
        )
    else:
        log.debug("Collection %s already exists", cfg.QDRANT_COLLECTION)


def get_vector_store() -> QdrantVectorStore:
    client = get_client()
    ensure_collection(client)
    return QdrantVectorStore(
        client=client,
        collection_name=cfg.QDRANT_COLLECTION,
        embedding=get_embedder(),
    )


def upsert(chunks: list[Document]) -> None:
    """
    Insert or replace chunks in the vector store.

    Uses chunk_hash as the point ID so re-ingesting the same content is a no-op
    and changed content overwrites the old vector.
    """
    if not chunks:
        return
    vs = get_vector_store()
    ids = [c.metadata["chunk_hash"] for c in chunks]
    log.info("Upserting %d chunks...", len(chunks))
    vs.add_documents(chunks, ids=ids)
    log.info("Done.")


def delete_by_doc_id(doc_id: str) -> None:
    """Delete all chunks that belong to a specific source document."""
    client = get_client()
    client.delete(
        collection_name=cfg.QDRANT_COLLECTION,
        points_selector=FilterSelector(
            filter=Filter(
                must=[FieldCondition(key="metadata.doc_id", match=MatchValue(value=doc_id))]
            )
        ),
    )
    log.info("Deleted chunks for doc_id=%s", doc_id)
