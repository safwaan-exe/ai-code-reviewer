"""
FastAPI application entry point.
"""

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import uvicorn
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from api.routes import router
from config import config
from logger import get_logger

logger = get_logger(__name__)

app = FastAPI(
    title="AI Code Review Assistant",
    description=(
        "Local AI-powered code review using Ollama (deepseek-coder), "
        "RAG with FAISS, and GitHub API integration."
    ),
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(router)


@app.get("/health", tags=["Health"])
async def health():
    from llm.ollama_client import OllamaClient
    client = OllamaClient()
    ollama_ok = client.health_check()
    return {
        "status": "ok",
        "ollama": "reachable" if ollama_ok else "unreachable",
        "model": config.ollama.model,
    }


if __name__ == "__main__":
    logger.info("Starting API on %s:%d", config.api.host, config.api.port)
    uvicorn.run(
        "api.main:app",
        host=config.api.host,
        port=config.api.port,
        reload=config.api.reload,
    )
