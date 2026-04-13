# 🤖 AI-Powered Code Review Assistant

A fully local, production-ready code review system using:
- **Ollama** (DeepSeek Coder) for LLM inference — no API costs
- **FAISS + sentence-transformers** for RAG (context-aware reviews)
- **PyGithub** for PR integration
- **FastAPI** for REST endpoints
- **CLI** for standalone testing

---

## 📁 Project Structure

```
ai_code_reviewer/
├── config.py                  # Central config (env-var driven)
├── logger.py                  # Logging setup
├── run_api.py                 # API server launcher
├── sample_bad_code.py         # Test file with intentional bugs
├── .env.example               # Environment template
├── requirements.txt
│
├── github/
│   └── github_client.py       # PR fetching, diff parsing, comment posting
│
├── llm/
│   ├── ollama_client.py       # Ollama HTTP client with retry + JSON repair
│   └── review_engine.py       # LLM review prompts + structured output parsing
│
├── rag/
│   ├── embeddings.py          # CodeChunker + FAISSStore
│   └── retriever.py           # RepositoryRetriever (index + search)
│
├── evaluation/
│   ├── scorer.py              # Quality scoring (0-100, per-category)
│   ├── benchmarker.py         # Before/after improvement comparison
│   └── comment_formatter.py  # Markdown comment builder for GitHub
│
├── api/
│   ├── main.py                # FastAPI app
│   ├── routes.py              # /review_pr + /benchmark_pr endpoints
│   └── schemas.py             # Pydantic request/response models
│
└── cli/
    └── main.py                # CLI (review, benchmark, health, review-pr)
```

---

## ⚙️ Setup Instructions

### 1. Install Ollama

```bash
# macOS / Linux
curl -fsSL https://ollama.com/install.sh | sh

# Windows: download from https://ollama.com/download
```

### 2. Pull the model

```bash
ollama pull deepseek-coder
```

### 3. Start Ollama server

```bash
ollama serve
# Runs on http://localhost:11434 by default
```

### 4. Clone & install Python dependencies

```bash
cd ai_code_reviewer
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate

pip install -r requirements.txt
```

### 5. Configure environment

```bash
cp .env.example .env
# Edit .env — set GITHUB_TOKEN at minimum
```

---

## 🚀 Running the API

```bash
python run_api.py
# → http://localhost:8000
# → Swagger docs: http://localhost:8000/docs
```

### Endpoints

| Method | Path | Description |
|--------|------|-------------|
| `POST` | `/review_pr` | Review a GitHub PR |
| `POST` | `/benchmark_pr` | Benchmark before/after improvement |
| `GET` | `/health` | Check Ollama connectivity |

### Example API call

```bash
curl -X POST http://localhost:8000/review_pr \
  -H "Content-Type: application/json" \
  -d '{
    "repo": "owner/repo",
    "pr_number": 42,
    "post_comment": true
  }'
```

---

## 🖥️ CLI Usage

```bash
# Check Ollama is running
python cli/main.py health

# Review a local file
python cli/main.py review --file sample_bad_code.py

# Review with RAG context from local repo
python cli/main.py review --file sample_bad_code.py --repo /path/to/repo

# Benchmark: generate improved version and compare scores
python cli/main.py benchmark --file sample_bad_code.py --show-improved

# Review a real GitHub PR (needs GITHUB_TOKEN)
python cli/main.py review-pr --repo owner/repo --pr-number 42

# Post the review as a GitHub PR comment
python cli/main.py review-pr --repo owner/repo --pr-number 42 --post-comment
```

---

## 🏗️ How It Works

```
GitHub PR
    │
    ▼
DiffParser          ← extracts added/removed lines per file
    │
    ▼
RepositoryRetriever ← embeds repo chunks → FAISS → retrieve top-k context
    │
    ▼
ReviewEngine        ← builds prompt (diff + RAG context) → Ollama LLM
    │
    ▼
OllamaClient        ← POST /api/generate → deepseek-coder
    │                  retries on failure, repairs invalid JSON
    ▼
ReviewResult        ← structured issues (file, line, category, severity)
    │
    ├── QualityScorer  → overall_score + category_scores
    │
    ├── Benchmarker    → generate improved code → re-review → compare
    │
    └── CommentFormatter → GitHub PR comment (summary + inline)
```

---

## 📊 Scoring System

| Severity | Deduction |
|----------|-----------|
| HIGH | -10 pts |
| MEDIUM | -5 pts |
| LOW | -2 pts |

Starting score: **100**. Categories scored independently:
`security`, `performance`, `readability`, `best_practices`, `maintainability`

---

## 🔧 Configuration

All settings via environment variables (see `.env.example`):

| Variable | Default | Description |
|----------|---------|-------------|
| `GITHUB_TOKEN` | *(required)* | GitHub personal access token |
| `OLLAMA_MODEL` | `deepseek-coder` | Ollama model name |
| `OLLAMA_BASE_URL` | `http://localhost:11434` | Ollama server URL |
| `OLLAMA_MAX_RETRIES` | `3` | LLM retry attempts |
| `RAG_TOP_K` | `5` | Retrieved context chunks |
| `EMBEDDING_MODEL` | `all-MiniLM-L6-v2` | Sentence transformer model |
| `API_PORT` | `8000` | FastAPI port |
| `GITHUB_POST_COMMENTS` | `true` | Enable GitHub PR comments |

---

## 🧪 Quick Test (No GitHub Needed)

```bash
# 1. Make sure Ollama is running with deepseek-coder
ollama serve &
ollama pull deepseek-coder

# 2. Activate venv
source .venv/bin/activate

# 3. Review the sample bad code file
python cli/main.py review --file sample_bad_code.py

# 4. Benchmark it
python cli/main.py benchmark --file sample_bad_code.py --show-improved
```

Expected output: multiple HIGH/MEDIUM severity issues detected (SQL injection,
pickle deserialization, shell injection, hardcoded secrets, etc.)

---

## 📝 Notes

- Only **changed lines** (additions) from the diff are sent to the LLM — not entire files
- JSON output from LLM is validated and auto-repaired with up to 3 retry attempts
- RAG context is trimmed to stay within token budget (`RAG_MAX_CONTEXT_TOKENS`)
- GitHub inline comments use simplified diff position; summary comments always work
