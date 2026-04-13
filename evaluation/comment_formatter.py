"""
Formats review results into human-readable GitHub PR comments.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from llm.review_engine import CodeIssue


SEV_EMOJI = {"HIGH": "🔴", "MEDIUM": "🟡", "LOW": "🟢"}
CAT_EMOJI = {
    "security": "🔒",
    "performance": "⚡",
    "readability": "📖",
    "best_practices": "✅",
    "maintainability": "🔧",
}


class CommentFormatter:
    """Build markdown summary and inline comment bodies."""

    def format_summary(
        self,
        pr_number: int,
        pr_title: str,
        score_data: Dict[str, Any],
        all_issues: List[CodeIssue],
        benchmark_data: Optional[Dict] = None,
    ) -> str:
        overall = score_data["overall_score"]
        sev = score_data["severity_breakdown"]
        cat_scores = score_data["category_scores"]

        bar = self._score_bar(overall)
        lines = [
            f"## 🤖 AI Code Review Report — PR #{pr_number}",
            f"**{pr_title}**",
            "",
            f"### Overall Quality Score: `{overall}/100` {bar}",
            "",
            "| Severity | Count |",
            "|----------|-------|",
            f"| 🔴 HIGH | {sev['HIGH']} |",
            f"| 🟡 MEDIUM | {sev['MEDIUM']} |",
            f"| 🟢 LOW | {sev['LOW']} |",
            "",
            "### Category Scores",
            "| Category | Score |",
            "|----------|-------|",
        ]
        for cat, score in cat_scores.items():
            emoji = CAT_EMOJI.get(cat, "")
            lines.append(
                f"| {emoji} {cat.replace('_', ' ').title()} | {score}/100 |"
            )

        if all_issues:
            lines += ["", "### Issues Found", ""]
            for issue in all_issues[:20]:
                sev_e = SEV_EMOJI.get(issue.severity, "")
                cat_e = CAT_EMOJI.get(issue.category, "")
                lines.append(
                    f"- {sev_e} **[{issue.severity}]** {cat_e} "
                    f"`{issue.file}:{issue.line}` — {issue.description}"
                )
            if len(all_issues) > 20:
                lines.append(
                    f"\n_…and {len(all_issues) - 20} more issues "
                    f"(see inline comments)._"
                )

        if benchmark_data:
            lines += [
                "",
                "### Benchmark (Before → After Improvement)",
                f"- **Score**: `{benchmark_data['before_score']}` → "
                f"`{benchmark_data['after_score']}` "
                f"(+{benchmark_data['improvement']})",
                f"- **Issues Fixed**: {benchmark_data['issues_fixed']}",
                f"- **Remaining Issues**: {benchmark_data['remaining_issues']}",
            ]

        lines += [
            "",
            "---",
            "_Powered by AI Code Review Assistant "
            "(local Ollama + DeepSeek Coder)_",
        ]
        return "\n".join(lines)

    def format_inline_comments(
        self, issues: List[CodeIssue]
    ) -> List[Dict[str, Any]]:
        """Build inline comment dicts for GitHub review API."""
        comments = []
        for issue in issues:
            body_lines = [
                f"{SEV_EMOJI.get(issue.severity, '')} **{issue.severity}** — "
                f"{CAT_EMOJI.get(issue.category, '')} "
                f"{issue.category.replace('_', ' ').title()}",
                "",
                f"**Issue:** {issue.description}",
                "",
                f"**Suggestion:** {issue.suggestion}",
            ]
            if issue.fixed_code:
                body_lines += [
                    "",
                    "**Fixed code:**",
                    f"```python\n{issue.fixed_code}\n```",
                ]
            comments.append({
                "file": issue.file,
                "position": 1,
                "body": "\n".join(body_lines),
            })
        return comments

    @staticmethod
    def _score_bar(score: int) -> str:
        filled = round(score / 10)
        empty = 10 - filled
        return "█" * filled + "░" * empty
