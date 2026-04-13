"""
Convenience script to start the FastAPI server.
Run: python run_api.py
"""

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# Load .env file if present
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

import uvicorn
from config import config
from logger import get_logger

logger = get_logger("startup")

if __name__ == "__main__":
    logger.info("=" * 60)
    logger.info(" AI Code Review Assistant — API Server")
    logger.info("=" * 60)
    logger.info(" Ollama model : %s", config.ollama.model)
    logger.info(" Ollama URL   : %s", config.ollama.base_url)
    logger.info(" API          : http://%s:%d", config.api.host, config.api.port)
    logger.info(" Docs         : http://localhost:%d/docs", config.api.port)
    logger.info("=" * 60)

    uvicorn.run(
        "api.main:app",
        host=config.api.host,
        port=config.api.port,
        reload=config.api.reload,
        log_level=config.log_level.lower(),
    )
