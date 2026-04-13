"""
FastAPI route handlers for /review_pr and /benchmark_pr.
"""

from __future__ import annotations

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from typing import List, Optional

from fastapi import APIRouter, HTTPException, BackgroundTasks

from api.schemas import (
    ReviewPRRequest, ReviewResponse, ScoreOut, IssueOut,
    BenchmarkPRRequest, BenchmarkResponse, BenchmarkFileResult,
)
from gh_client.github_client import GitHubClient, PRInfo, FileDiff
from llm.review_engine import ReviewEngine, CodeIssue, ReviewResult
from rag.retriever import RepositoryRetriever
from evaluation.scorer import QualityScorer
from evaluation.benchmarker import Benchmarker
from evaluation.comment_formatter import CommentFormatter
from config import config
from logger import get_logger

logger = get_logger(__name__)
router = APIRouter()

# Shared singletons (lazy-initialised per request for simplicity)
_review_engine: Optional[ReviewEngine] = None
_scorer: Optional[QualityScorer] = None
_formatter: Optional[CommentFormatter] = None


def _get_engine() -> ReviewEngine:
    global _review_engine
    if _review_engine is None:
        _review_engine = ReviewEngine()
    return _review_engine


def _get_scorer() -> QualityScorer:
    global _scorer
    if _scorer is None:
        _scorer = QualityScorer()
    return _scorer


def _get_formatter() -> CommentFormatter:
    global _formatter
    if _formatter is None:
        _formatter = CommentFormatter()
    return _formatter


# ---------------------------------------------------------------------------
# /review_pr
# ---------------------------------------------------------------------------

@router.post("/review_pr", response_model=ReviewResponse, tags=["Review"])
async def review_pr(req: ReviewPRRequest):
    """
    Fetch a GitHub PR, analyse changed code with the local LLM,
    and optionally post results as a PR comment.
    """
    logger.info("review_pr: repo=%s pr=%d", req.repo, req.pr_number)

    # 1. Fetch PR
    try:
        gh = GitHubClient()
        pr_info: PRInfo = gh.get_pr(req.repo, req.pr_number)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"GitHub error: {exc}")

    if not pr_info.file_diffs:
        raise HTTPException(status_code=422, detail="No supported files found in PR diff.")

    # 2. Build RAG index (optional)
    retriever = RepositoryRetriever()
    if req.index_repo_path:
        retriever.index_directory(req.index_repo_path)

    # 3. Review each file
    engine = _get_engine()
    scorer = _get_scorer()
    all_issues: List[CodeIssue] = []

    for fd in pr_info.file_diffs:
        rag_ctx = retriever.retrieve(fd.changed_code)
        result: ReviewResult = engine.review_diff(
            filename=fd.filename,
            added_lines=fd.added_lines,
            removed_lines=fd.removed_lines,
            rag_context=rag_ctx,
        )
        all_issues.extend(result.issues)

    # 4. Score
    score_data = scorer.score(all_issues)

    # 5. Post comment
    comment_posted = False
    if req.post_comment and config.github.post_comments:
        formatter = _get_formatter()
        summary = formatter.format_summary(
            pr_number=pr_info.number,
            pr_title=pr_info.title,
            score_data=score_data,
            all_issues=all_issues,
        )
        inline = formatter.format_inline_comments(all_issues)
        try:
            gh.post_review(req.repo, req.pr_number, summary, inline)
            comment_posted = True
        except Exception as exc:
            logger.warning("Failed to post comment: %s", exc)

    # 6. Build response
    return ReviewResponse(
        pr_number=pr_info.number,
        repo=req.repo,
        score=ScoreOut(**score_data),
        issues=[IssueOut(**{
            "file": i.file, "line": i.line, "category": i.category,
            "severity": i.severity, "description": i.description,
            "suggestion": i.suggestion, "fixed_code": i.fixed_code,
        }) for i in all_issues],
        files_reviewed=len(pr_info.file_diffs),
        comment_posted=comment_posted,
    )


# ---------------------------------------------------------------------------
# /benchmark_pr
# ---------------------------------------------------------------------------

@router.post("/benchmark_pr", response_model=BenchmarkResponse, tags=["Benchmark"])
async def benchmark_pr(req: BenchmarkPRRequest):
    """
    Run before/after benchmarking for each changed file in a PR.
    """
    logger.info("benchmark_pr: repo=%s pr=%d", req.repo, req.pr_number)

    try:
        gh = GitHubClient()
        pr_info: PRInfo = gh.get_pr(req.repo, req.pr_number)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"GitHub error: {exc}")

    if not pr_info.file_diffs:
        raise HTTPException(status_code=422, detail="No supported files found in PR diff.")

    retriever = RepositoryRetriever()
    if req.index_repo_path:
        retriever.index_directory(req.index_repo_path)

    benchmarker = Benchmarker(review_engine=_get_engine(), scorer=_get_scorer())
    results: List[BenchmarkFileResult] = []
    total_improvement = 0

    for fd in pr_info.file_diffs:
        rag_ctx = retriever.retrieve(fd.changed_code)
        report = benchmarker.benchmark(
            filename=fd.filename,
            original_lines=fd.added_lines,
            rag_context=rag_ctx,
        )
        results.append(BenchmarkFileResult(
            file=report["file"],
            before_score=report["before_score"],
            after_score=report["after_score"],
            improvement=report["improvement"],
            issues_fixed=report["issues_fixed"],
            remaining_issues=report["remaining_issues"],
        ))
        total_improvement += report["improvement"]

    avg_improvement = round(total_improvement / len(results), 1) if results else 0

    return BenchmarkResponse(
        pr_number=pr_info.number,
        repo=req.repo,
        files_benchmarked=len(results),
        results=results,
        aggregate={
            "total_files": len(results),
            "avg_improvement": avg_improvement,
            "total_issues_fixed": sum(r.issues_fixed for r in results),
            "total_remaining_issues": sum(r.remaining_issues for r in results),
        },
    )
