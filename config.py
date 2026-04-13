"""
Central configuration for AI Code Review Assistant.
All settings are read from environment variables with sensible defaults.
"""

import os
from dataclasses import dataclass, field
from typing import List


@dataclass
class OllamaConfig:
    base_url: str = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
    model: str = os.getenv("OLLAMA_MODEL", "deepseek-coder")
    timeout: int = int(os.getenv("OLLAMA_TIMEOUT", "300"))
    max_retries: int = int(os.getenv("OLLAMA_MAX_RETRIES", "3"))
    retry_delay: float = float(os.getenv("OLLAMA_RETRY_DELAY", "2.0"))


@dataclass
class RAGConfig:
    embedding_model: str = os.getenv("EMBEDDING_MODEL", "all-MiniLM-L6-v2")
    top_k: int = int(os.getenv("RAG_TOP_K", "5"))
    chunk_size: int = int(os.getenv("RAG_CHUNK_SIZE", "300"))
    chunk_overlap: int = int(os.getenv("RAG_CHUNK_OVERLAP", "50"))
    max_context_tokens: int = int(os.getenv("RAG_MAX_CONTEXT_TOKENS", "2000"))
    faiss_index_path: str = os.getenv("FAISS_INDEX_PATH", "./faiss_index")


@dataclass
class GitHubConfig:
    token: str = os.getenv("GITHUB_TOKEN", "")
    post_comments: bool = os.getenv("GITHUB_POST_COMMENTS", "true").lower() == "true"
    max_files_per_pr: int = int(os.getenv("MAX_FILES_PER_PR", "20"))


@dataclass
class ScoringConfig:
    base_score: int = 100
    deductions: dict = field(default_factory=lambda: {
        "LOW": 2,
        "MEDIUM": 5,
        "HIGH": 10,
    })
    categories: List[str] = field(default_factory=lambda: [
        "security",
        "performance",
        "readability",
        "best_practices",
        "maintainability",
    ])


@dataclass
class APIConfig:
    host: str = os.getenv("API_HOST", "0.0.0.0")
    port: int = int(os.getenv("API_PORT", "8000"))
    reload: bool = os.getenv("API_RELOAD", "false").lower() == "true"


@dataclass
class AppConfig:
    ollama: OllamaConfig = field(default_factory=OllamaConfig)
    rag: RAGConfig = field(default_factory=RAGConfig)
    github: GitHubConfig = field(default_factory=GitHubConfig)
    scoring: ScoringConfig = field(default_factory=ScoringConfig)
    api: APIConfig = field(default_factory=APIConfig)
    log_level: str = os.getenv("LOG_LEVEL", "INFO")
    supported_extensions: List[str] = field(default_factory=lambda: [
        ".py", ".js", ".ts", ".java", ".go", ".rb", ".rs", ".cpp", ".c", ".cs"
    ])


# Singleton config instance
config = AppConfig()
