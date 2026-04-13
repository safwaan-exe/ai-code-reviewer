"""
Benchmarking system: compare code quality BEFORE and AFTER LLM-suggested improvements.
"""

from __future__ import annotations

from typing import Dict, List, Optional

from llm.review_engine import ReviewEngine, CodeIssue, ReviewResult
from evaluation.scorer import QualityScorer
from logger import get_logger

logger = get_logger(__name__)


class Benchmarker:
    """
    For a given file's changed code:
    1. Review the original → score it
    2. Generate an improved version
    3. Review the improved code → score it
    4. Return a comparison report
    """

    def __init__(
        self,
        review_engine: Optional[ReviewEngine] = None,
        scorer: Optional[QualityScorer] = None,
    ):
        self.engine = review_engine or ReviewEngine()
        self.scorer = scorer or QualityScorer()

    def benchmark(
        self,
        filename: str,
        original_lines: List[str],
        rag_context: str = "",
    ) -> Dict:
        """
        Run before/after benchmark on a file's changed lines.
        Returns a structured comparison dict.
        """
        logger.info("Benchmarking: %s", filename)

        # --- BEFORE ---
        before_result: ReviewResult = self.engine.review_diff(
            filename=filename,
            added_lines=original_lines,
            removed_lines=[],
            rag_context=rag_context,
        )
        before_score_data = self.scorer.score(before_result.issues)

        # --- Generate improved code ---
        original_code = "\n".join(original_lines)
        improved_code = self.engine.generate_improved_code(
            filename=filename,
            code=original_code,
            issues=before_result.issues,
        )

        # --- AFTER ---
        improved_lines = improved_code.splitlines() if improved_code else original_lines
        after_result: ReviewResult = self.engine.review_diff(
            filename=filename,
            added_lines=improved_lines,
            removed_lines=[],
            rag_context=rag_context,
        )
        after_score_data = self.scorer.score(after_result.issues)

        # --- Comparison ---
        before_score = before_score_data["overall_score"]
        after_score = after_score_data["overall_score"]
        improvement = after_score - before_score
        before_issues = len(before_result.issues)
        after_issues = len(after_result.issues)
        issues_fixed = max(0, before_issues - after_issues)

        report = {
            "file": filename,
            "before_score": before_score,
            "after_score": after_score,
            "improvement": improvement,
            "issues_fixed": issues_fixed,
            "remaining_issues": after_issues,
            "before_details": {
                "score_breakdown": before_score_data,
                "issues": before_result.to_dict()["issues"],
            },
            "after_details": {
                "score_breakdown": after_score_data,
                "issues": after_result.to_dict()["issues"],
            },
            "improved_code": improved_code,
        }

        logger.info(
            "Benchmark %s: %d → %d (+%d) | Fixed: %d | Remaining: %d",
            filename, before_score, after_score, improvement, issues_fixed, after_issues,
        )
        return report
