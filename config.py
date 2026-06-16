import os
from dotenv import load_dotenv

load_dotenv()


class Config:
    # Qdrant
    QDRANT_URL: str = os.environ.get("QDRANT_URL", "http://qdrant:6333")
    QDRANT_COLLECTION: str = os.environ.get("QDRANT_COLLECTION", "knowledge_base")

    # Confluence
    CONFLUENCE_URL: str = os.environ.get("CONFLUENCE_URL", "")
    CONFLUENCE_USERNAME: str = os.environ.get("CONFLUENCE_USERNAME", "")
    CONFLUENCE_API_KEY: str = os.environ.get("CONFLUENCE_API_KEY", "")
    CONFLUENCE_SPACE_KEYS: list[str] = [
        k.strip()
        for k in os.environ.get("CONFLUENCE_SPACE_KEYS", "").split(",")
        if k.strip()
    ]

    # Embedding
    EMBEDDING_MODEL: str = os.environ.get("EMBEDDING_MODEL", "BAAI/bge-m3")
    EMBEDDING_DEVICE: str = os.environ.get("EMBEDDING_DEVICE", "cpu")

    # Chunking
    CHUNK_SIZE: int = int(os.environ.get("CHUNK_SIZE", "512"))
    CHUNK_OVERLAP: int = int(os.environ.get("CHUNK_OVERLAP", "64"))

    # State directory (for incremental sync timestamps)
    STATE_DIR: str = os.environ.get("STATE_DIR", "/app/state")

    # Jira
    JIRA_URL: str = os.environ.get("JIRA_URL", "")

    # GitHub
    GITHUB_TOKEN: str = os.environ.get("GITHUB_TOKEN", "")


cfg = Config()
