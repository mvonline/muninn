import logging
from functools import lru_cache
from langchain_huggingface import HuggingFaceEmbeddings
from config import cfg

log = logging.getLogger(__name__)


@lru_cache(maxsize=1)
def get_embedder() -> HuggingFaceEmbeddings:
    log.info("Loading embedding model: %s (device=%s)", cfg.EMBEDDING_MODEL, cfg.EMBEDDING_DEVICE)
    return HuggingFaceEmbeddings(
        model_name=cfg.EMBEDDING_MODEL,
        model_kwargs={"device": cfg.EMBEDDING_DEVICE},
        encode_kwargs={"normalize_embeddings": True, "batch_size": 64},
    )
