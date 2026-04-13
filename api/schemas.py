"""
Pydantic schemas for the FastAPI endpoints.
"""

from __future__ import annotations

from typing import Dict, List, Optional, Any
from pydantic import BaseModel, Field


class ReviewPRRequest(BaseModel):
    repo: str = Field(..., example="owner/repo", description="GitHub repo in 'owner/repo' format")
    pr_number: int = Field(..., gt=0, description="Pull request number")
    post_comment: bool = Field(True, description="Whether to post the review as a PR comment")
    index_repo_path: Optional[str] = Field(None, description="Local path to index for RAG context")


class BenchmarkPRRequest(BaseModel):
    repo: str = Field(..., example="owner/repo")
    pr_number: int = Field(..., gt=0)
    index_repo_path: Optional[str] = Field(None)


class IssueOut(BaseModel):
    file: str
    line: str
    category: str
    severity: str
    description: str
    suggestion: str
    fixed_code: str


class ScoreOut(BaseModel):
    overall_score: int
    category_scores: Dict[str, int]
    issue_count: int
    severity_breakdown: Dict[str, int]


class ReviewResponse(BaseModel):
    pr_number: int
    repo: str
    score: ScoreOut
    issues: List[IssueOut]
    files_reviewed: int
    comment_posted: bool


class BenchmarkFileResult(BaseModel):
    file: str
    before_score: int
    after_score: int
    improvement: int
    issues_fixed: int
    remaining_issues: int


class BenchmarkResponse(BaseModel):
    pr_number: int
    repo: str
    files_benchmarked: int
    results: List[BenchmarkFileResult]
    aggregate: Dict[str, Any]
