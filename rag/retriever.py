"""
RAG retriever: indexes a repository and retrieves context for PR reviews.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import List, Optional

from rag.embeddings import CodeChunker, CodeChunk, FAISSStore
from config import config
from logger import get_logger

logger = get_logger(__name__)


class RepositoryRetriever:
    """
    Index an entire local repository (or set of files) into FAISS,
    then retrieve relevant context for a query (usually a code diff).
    """

    def __init__(self, store: Optional[FAISSStore] = None):
        self.store = store or FAISSStore()
        self.chunker = CodeChunker()

    # ------------------------------------------------------------------
    # Indexing
    # ------------------------------------------------------------------

    def index_directory(self, root: str) -> int:
        """Walk a directory and index all supported source files."""
        total = 0
        root_path = Path(root)
        for ext in config.supported_extensions:
            for path in root_path.rglob(f"*{ext}"):
                if self._should_skip(path):
                    continue
                try:
                    text = path.read_text(encoding="utf-8", errors="ignore")
                    chunks = self.chunker.chunk_text(text, source=str(path))
                    self.store.add_chunks(chunks)
                    total += len(chunks)
                    logger.debug("Indexed %s (%d chunks)", path, len(chunks))
                except OSError as exc:
                    logger.warning("Could not read %s: %s", path, exc)
        logger.info("Indexed %d chunks from %s.", total, root)
        return total

    def index_code_string(self, code: str, source: str = "<inline>") -> None:
        """Index a raw code string (e.g. file content fetched from GitHub API)."""
        chunks = self.chunker.chunk_text(code, source=source)
        self.store.add_chunks(chunks)

    # ------------------------------------------------------------------
    # Retrieval
    # ------------------------------------------------------------------

    def retrieve(self, query: str, top_k: Optional[int] = None) -> str:
        """Retrieve relevant code snippets and return them as a context string."""
        k = top_k or config.rag.top_k
        results = self.store.search(query, top_k=k)
        if not results:
            return ""

        parts: List[str] = []
        total_chars = 0
        max_chars = config.rag.max_context_tokens * 4  # rough char limit

        for chunk, dist in results:
            snippet = f"# Source: {chunk.source} (line ~{chunk.start_line})\n{chunk.text}"
            if total_chars + len(snippet) > max_chars:
                break
            parts.append(snippet)
            total_chars += len(snippet)

        context = "\n\n---\n\n".join(parts)
        logger.debug("Retrieved %d context chunks (%d chars).", len(parts), total_chars)
        return context

    # ------------------------------------------------------------------
    # Persistence
    # ------------------------------------------------------------------

    def save(self) -> None:
        self.store.save()

    def load(self) -> bool:
        return self.store.load()

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _should_skip(path: Path) -> bool:
        skip_dirs = {".git", "__pycache__", "node_modules", ".venv", "venv", "dist", "build"}
        return any(part in skip_dirs for part in path.parts)
