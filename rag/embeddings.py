"""
RAG module: chunk code, embed with sentence-transformers, store in FAISS.
"""

from __future__ import annotations

import pickle
from pathlib import Path
from typing import List, Tuple

import faiss
import numpy as np
from sentence_transformers import SentenceTransformer

from config import config
from logger import get_logger

logger = get_logger(__name__)


class CodeChunk:
    """A chunk of source code with metadata."""
    def __init__(self, text: str, source: str, start_line: int = 0):
        self.text = text
        self.source = source
        self.start_line = start_line

    def __repr__(self) -> str:
        return f"<CodeChunk source={self.source!r} line~{self.start_line}>"


class CodeChunker:
    """Split source code into overlapping text chunks."""

    def __init__(
        self,
        chunk_size: int = config.rag.chunk_size,
        overlap: int = config.rag.chunk_overlap,
    ):
        self.chunk_size = chunk_size
        self.overlap = overlap

    def chunk_text(self, text: str, source: str) -> List[CodeChunk]:
        lines = text.splitlines()
        chunks: List[CodeChunk] = []
        step = max(1, self.chunk_size - self.overlap)
        i = 0
        while i < len(lines):
            window = lines[i: i + self.chunk_size]
            chunk_text = "\n".join(window)
            if chunk_text.strip():
                chunks.append(CodeChunk(chunk_text, source=source, start_line=i + 1))
            i += step
        return chunks


class FAISSStore:
    """FAISS-backed vector store for code chunks."""

    def __init__(self, index_path: str = config.rag.faiss_index_path):
        self.index_path = Path(index_path)
        self.model = SentenceTransformer(config.rag.embedding_model)
        self.dim: int = self.model.get_sentence_embedding_dimension()
        self.index: faiss.Index = faiss.IndexFlatL2(self.dim)
        self.chunks: List[CodeChunk] = []
        logger.info(
            "FAISSStore ready — dim=%d, model=%s",
            self.dim, config.rag.embedding_model,
        )

    def add_chunks(self, chunks: List[CodeChunk]) -> None:
        if not chunks:
            return
        texts = [c.text for c in chunks]
        vectors = self.model.encode(
            texts, show_progress_bar=False, convert_to_numpy=True
        ).astype(np.float32)
        self.index.add(vectors)
        self.chunks.extend(chunks)
        logger.info("Added %d chunks (total: %d).", len(chunks), len(self.chunks))

    def search(
        self, query: str, top_k: int = config.rag.top_k
    ) -> List[Tuple[CodeChunk, float]]:
        if not self.chunks:
            return []
        q_vec = self.model.encode(
            [query], convert_to_numpy=True
        ).astype(np.float32)
        k = min(top_k, len(self.chunks))
        distances, indices = self.index.search(q_vec, k)
        results: List[Tuple[CodeChunk, float]] = []
        for dist, idx in zip(distances[0], indices[0]):
            if idx >= 0:
                results.append((self.chunks[idx], float(dist)))
        return results

    def save(self) -> None:
        self.index_path.mkdir(parents=True, exist_ok=True)
        faiss.write_index(self.index, str(self.index_path / "index.faiss"))
        with open(self.index_path / "chunks.pkl", "wb") as f:
            pickle.dump(self.chunks, f)
        logger.info("FAISS index saved to %s.", self.index_path)

    def load(self) -> bool:
        idx_file = self.index_path / "index.faiss"
        chunks_file = self.index_path / "chunks.pkl"
        if not idx_file.exists() or not chunks_file.exists():
            logger.info("No saved FAISS index found — starting fresh.")
            return False
        self.index = faiss.read_index(str(idx_file))
        with open(chunks_file, "rb") as f:
            self.chunks = pickle.load(f)
        logger.info("Loaded FAISS index with %d chunks.", len(self.chunks))
        return True
