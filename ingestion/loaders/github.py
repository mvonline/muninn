import logging
import subprocess
import tempfile
from pathlib import Path

from langchain.schema import Document
from langchain.text_splitter import Language, RecursiveCharacterTextSplitter

log = logging.getLogger(__name__)

# Maps file extension → LangChain Language enum for code-aware splitting
_LANG_MAP: dict[str, Language] = {
    ".py":    Language.PYTHON,
    ".js":    Language.JS,
    ".jsx":   Language.JS,
    ".ts":    Language.TS,
    ".tsx":   Language.TS,
    ".java":  Language.JAVA,
    ".go":    Language.GO,
    ".rb":    Language.RUBY,
    ".rs":    Language.RUST,
    ".c":     Language.C,
    ".cpp":   Language.CPP,
    ".h":     Language.CPP,
    ".hpp":   Language.CPP,
    ".cs":    Language.CSHARP,
    ".kt":    Language.KOTLIN,
    ".scala": Language.SCALA,
    ".swift": Language.SWIFT,
    ".php":   Language.PHP,
    ".md":    Language.MARKDOWN,
    ".mdx":   Language.MARKDOWN,
    ".html":  Language.HTML,
    ".htm":   Language.HTML,
}

_PLAIN_EXTENSIONS = {
    ".txt", ".rst", ".yaml", ".yml", ".toml",
    ".json", ".xml", ".sh", ".ini", ".cfg", ".env.example",
}

_SKIP_DIRS = {
    ".git", "node_modules", "__pycache__", "venv", ".venv",
    "dist", "build", ".next", "vendor", "target", ".tox",
    "coverage", ".mypy_cache", ".pytest_cache",
}

_MAX_FILE_BYTES = 150_000  # skip files larger than 150 KB
_CHUNK_SIZE = 1000
_CHUNK_OVERLAP = 150


class GitHubLoader:
    def __init__(self, token: str = ""):
        self.token = token

    def load_repo(self, repo_url: str, branch: str = "main") -> list[Document]:
        clone_url = repo_url
        if self.token and repo_url.startswith("https://"):
            clone_url = repo_url.replace("https://", f"https://{self.token}@")

        with tempfile.TemporaryDirectory() as tmpdir:
            log.info("Cloning %s @ %s", repo_url, branch)
            result = subprocess.run(
                ["git", "clone", "--depth=1", f"--branch={branch}", clone_url, tmpdir],
                capture_output=True,
                text=True,
            )
            if result.returncode != 0:
                raise RuntimeError(f"git clone failed: {result.stderr.strip()}")

            log.info("Clone complete, walking files…")
            return self._walk(tmpdir, repo_url, branch)

    def _walk(self, root: str, repo_url: str, branch: str) -> list[Document]:
        docs: list[Document] = []
        root_path = Path(root)

        for path in sorted(root_path.rglob("*")):
            if path.is_dir():
                continue
            if any(part in _SKIP_DIRS for part in path.parts):
                continue
            if path.stat().st_size > _MAX_FILE_BYTES:
                log.debug("Skipping large file: %s", path)
                continue

            suffix = path.suffix.lower()
            if suffix not in _LANG_MAP and suffix not in _PLAIN_EXTENSIONS:
                continue

            try:
                text = path.read_text(encoding="utf-8", errors="ignore").strip()
            except Exception:
                continue

            if not text:
                continue

            rel = str(path.relative_to(root_path))
            language = _LANG_MAP.get(suffix)

            if language:
                splitter = RecursiveCharacterTextSplitter.from_language(
                    language=language,
                    chunk_size=_CHUNK_SIZE,
                    chunk_overlap=_CHUNK_OVERLAP,
                )
            else:
                splitter = RecursiveCharacterTextSplitter(
                    chunk_size=_CHUNK_SIZE,
                    chunk_overlap=_CHUNK_OVERLAP,
                )

            chunks = splitter.create_documents(
                [text],
                metadatas=[{
                    "source":   "github",
                    "repo":     repo_url,
                    "branch":   branch,
                    "file":     rel,
                    "language": suffix.lstrip("."),
                    "title":    rel,
                }],
            )
            docs.extend(chunks)

        log.info("Produced %d chunks from repo %s", len(docs), repo_url)
        return docs
