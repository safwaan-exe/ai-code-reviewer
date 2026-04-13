"""
Scoring system: compute overall and per-category quality scores from review issues.
"""

from __future__ import annotations

from typing import Dict, List

from llm.review_engine import CodeIssue
from config import config
from logger import get_logger

logger = get_logger(__name__)


class QualityScorer:
    """
    Compute a 0-100 quality score starting from 100 and deducting points
    based on severity of issues found.
    """

    def __init__(self):
        self.base_score: int = config.scoring.base_score
        self.deductions: Dict[str, int] = config.scoring.deductions
        self.categories: List[str] = config.scoring.categories

    def score(self, issues: List[CodeIssue]) -> Dict:
        """
        Returns:
          {
            "overall_score": int,
            "category_scores": {cat: int, ...},
            "issue_count": int,
            "severity_breakdown": {LOW: n, MEDIUM: n, HIGH: n}
          }
        """
        overall = self.base_score
        category_deductions: Dict[str, int] = {cat: 0 for cat in self.categories}
        severity_counts: Dict[str, int] = {"LOW": 0, "MEDIUM": 0, "HIGH": 0}

        for issue in issues:
            sev = issue.severity.upper()
            deduct = self.deductions.get(sev, 0)
            overall -= deduct

            cat = issue.category.lower()
            if cat in category_deductions:
                category_deductions[cat] += deduct

            if sev in severity_counts:
                severity_counts[sev] += 1

        overall = max(0, overall)

        # Per-category scores: start at 100, subtract that category's deductions
        category_scores: Dict[str, int] = {}
        for cat in self.categories:
            cat_score = max(0, self.base_score - category_deductions[cat])
            category_scores[cat] = cat_score

        result = {
            "overall_score": overall,
            "category_scores": category_scores,
            "issue_count": len(issues),
            "severity_breakdown": severity_counts,
        }
        logger.info(
            "Score: %d/100 | Issues: %d (H:%d M:%d L:%d)",
            overall,
            len(issues),
            severity_counts["HIGH"],
            severity_counts["MEDIUM"],
            severity_counts["LOW"],
        )
        return result
