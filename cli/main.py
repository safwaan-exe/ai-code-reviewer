"""
CLI interface for testing the code review assistant without GitHub.
Usage:
  python cli/main.py review --file path/to/file.py
  python cli/main.py review --diff path/to/file.py --repo /local/repo
  python cli/main.py benchmark --file path/to/file.py
  python cli/main.py health
"""

from __future__ import annotations

import argparse
import json
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from llm.ollama_client import OllamaClient
from llm.review_engine import ReviewEngine
from rag.retriever import RepositoryRetriever
from evaluation.scorer import QualityScorer
from evaluation.benchmarker import Benchmarker
from evaluation.comment_formatter import CommentFormatter
from logger import get_logger

logger = get_logger("cli")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _read_file(path: str) -> list[str]:
    with open(path, encoding="utf-8") as f:
        return f.read().splitlines()


def _print_json(data: dict) -> None:
    print(json.dumps(data, indent=2))


def _print_score(score_data: dict) -> None:
    overall = score_data["overall_score"]
    bar = "█" * round(overall / 10) + "░" * (10 - round(overall / 10))
    print(f"\n{'='*60}")
    print(f"  QUALITY SCORE: {overall}/100  [{bar}]")
    print(f"{'='*60}")
    sev = score_data["severity_breakdown"]
    print(f"  🔴 HIGH:   {sev['HIGH']}  |  🟡 MEDIUM: {sev['MEDIUM']}  |  🟢 LOW: {sev['LOW']}")
    print(f"  Total issues: {score_data['issue_count']}")
    print(f"\n  Category Scores:")
    for cat, sc in score_data["category_scores"].items():
        bar2 = "█" * round(sc / 10) + "░" * (10 - round(sc / 10))
        print(f"    {cat:<20} {sc:>3}/100  {bar2}")
    print()


def _print_issues(issues: list) -> None:
    if not issues:
        print("\n  ✅ No issues found!\n")
        return
    sev_sym = {"HIGH": "🔴", "MEDIUM": "🟡", "LOW": "🟢"}
    cat_sym = {"security": "🔒", "performance": "⚡", "readability": "📖",
               "best_practices": "✅", "maintainability": "🔧"}
    print(f"\n  Found {len(issues)} issue(s):\n")
    for i, issue in enumerate(issues, 1):
        print(f"  [{i}] {sev_sym.get(issue.severity, '')} {issue.severity} | "
              f"{cat_sym.get(issue.category, '')} {issue.category} | "
              f"Line {issue.line} in {issue.file}")
        print(f"      📝 {issue.description}")
        print(f"      💡 {issue.suggestion}")
        if issue.fixed_code:
            print(f"      🔧 Fixed:\n         {issue.fixed_code[:200]}")
        print()


# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------

def cmd_health(_args) -> None:
    """Check that Ollama is running and reachable."""
    client = OllamaClient()
    ok = client.health_check()
    if ok:
        print(f"✅ Ollama is reachable at {client.base_url}")
        print(f"   Model: {client.model}")
    else:
        print(f"❌ Ollama is NOT reachable at {client.base_url}")
        print("   Make sure Ollama is running: `ollama serve`")
        print(f"   And the model is pulled: `ollama pull {client.model}`")
        sys.exit(1)


def cmd_review(args) -> None:
    """Review a local file or set of added lines."""
    if not os.path.isfile(args.file):
        print(f"❌ File not found: {args.file}")
        sys.exit(1)

    lines = _read_file(args.file)
    filename = os.path.basename(args.file)

    # Optional RAG context from a local repo
    retriever = RepositoryRetriever()
    rag_ctx = ""
    if args.repo:
        print(f"📚 Indexing repo: {args.repo} ...")
        retriever.index_directory(args.repo)
        rag_ctx = retriever.retrieve("\n".join(lines[:50]))

    print(f"\n🔍 Reviewing: {filename} ({len(lines)} lines) ...")

    engine = ReviewEngine()
    result = engine.review_diff(
        filename=filename,
        added_lines=lines,
        removed_lines=[],
        rag_context=rag_ctx,
    )

    scorer = QualityScorer()
    score_data = scorer.score(result.issues)

    _print_score(score_data)
    _print_issues(result.issues)

    if args.json:
        _print_json({
            "score": score_data,
            "issues": result.to_dict()["issues"],
        })


def cmd_benchmark(args) -> None:
    """Benchmark a file: review, improve, re-review, compare."""
    if not os.path.isfile(args.file):
        print(f"❌ File not found: {args.file}")
        sys.exit(1)

    lines = _read_file(args.file)
    filename = os.path.basename(args.file)

    retriever = RepositoryRetriever()
    rag_ctx = ""
    if args.repo:
        print(f"📚 Indexing repo: {args.repo} ...")
        retriever.index_directory(args.repo)
        rag_ctx = retriever.retrieve("\n".join(lines[:50]))

    print(f"\n📊 Benchmarking: {filename} ...")

    benchmarker = Benchmarker()
    report = benchmarker.benchmark(
        filename=filename,
        original_lines=lines,
        rag_context=rag_ctx,
    )

    print(f"\n{'='*60}")
    print(f"  BENCHMARK RESULTS: {filename}")
    print(f"{'='*60}")
    before = report["before_score"]
    after = report["after_score"]
    imp = report["improvement"]
    arrow = "⬆️" if imp > 0 else ("⬇️" if imp < 0 else "➡️")
    print(f"  Before Score : {before}/100")
    print(f"  After Score  : {after}/100  {arrow} ({imp:+d})")
    print(f"  Issues Fixed : {report['issues_fixed']}")
    print(f"  Remaining    : {report['remaining_issues']}")
    print()

    if args.show_improved and report.get("improved_code"):
        print("  === IMPROVED CODE ===")
        print(report["improved_code"][:2000])
        print()

    if args.json:
        _print_json(report)


def cmd_review_pr(args) -> None:
    """Review a real GitHub PR from the CLI (requires GITHUB_TOKEN)."""
    from gh_client.github_client import GitHubClient
    from llm.review_engine import CodeIssue

    try:
        gh = GitHubClient()
        pr_info = gh.get_pr(args.repo, args.pr_number)
    except Exception as exc:
        print(f"❌ GitHub error: {exc}")
        sys.exit(1)

    print(f"\n🔍 Reviewing PR #{pr_info.number}: {pr_info.title}")
    print(f"   Files: {len(pr_info.file_diffs)}")

    retriever = RepositoryRetriever()
    if args.index:
        print(f"📚 Indexing: {args.index} ...")
        retriever.index_directory(args.index)

    engine = ReviewEngine()
    scorer = QualityScorer()
    formatter = CommentFormatter()
    all_issues: list[CodeIssue] = []

    for fd in pr_info.file_diffs:
        rag_ctx = retriever.retrieve(fd.changed_code)
        result = engine.review_diff(
            filename=fd.filename,
            added_lines=fd.added_lines,
            removed_lines=fd.removed_lines,
            rag_context=rag_ctx,
        )
        all_issues.extend(result.issues)
        print(f"   ✔ {fd.filename}: {len(result.issues)} issue(s)")

    score_data = scorer.score(all_issues)
    _print_score(score_data)
    _print_issues(all_issues)

    if args.post_comment:
        summary = formatter.format_summary(
            pr_number=pr_info.number,
            pr_title=pr_info.title,
            score_data=score_data,
            all_issues=all_issues,
        )
        inline = formatter.format_inline_comments(all_issues)
        gh.post_review(args.repo, args.pr_number, summary, inline)
        print("✅ Review comment posted to GitHub.")

    if args.json:
        _print_json({"score": score_data, "issues": [
            {"file": i.file, "line": i.line, "category": i.category,
             "severity": i.severity, "description": i.description}
            for i in all_issues
        ]})


# ---------------------------------------------------------------------------
# Argument parser
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ai-review",
        description="AI-Powered Code Review Assistant (local Ollama + DeepSeek Coder)",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    # health
    sub.add_parser("health", help="Check if Ollama is running")

    # review (local file)
    r = sub.add_parser("review", help="Review a local source file")
    r.add_argument("--file", required=True, help="Path to the Python file to review")
    r.add_argument("--repo", default=None, help="Local repo path for RAG context")
    r.add_argument("--json", action="store_true", help="Also output raw JSON")

    # benchmark (local file)
    b = sub.add_parser("benchmark", help="Benchmark before/after improvement for a file")
    b.add_argument("--file", required=True, help="Path to the Python file")
    b.add_argument("--repo", default=None, help="Local repo path for RAG context")
    b.add_argument("--show-improved", action="store_true", help="Print improved code")
    b.add_argument("--json", action="store_true", help="Also output raw JSON")

    # review-pr (GitHub PR)
    rp = sub.add_parser("review-pr", help="Review a GitHub pull request")
    rp.add_argument("--repo", required=True, help="GitHub repo (owner/repo)")
    rp.add_argument("--pr-number", required=True, type=int, help="PR number")
    rp.add_argument("--index", default=None, help="Local repo path for RAG indexing")
    rp.add_argument("--post-comment", action="store_true", help="Post review to GitHub PR")
    rp.add_argument("--json", action="store_true", help="Output raw JSON")

    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()

    dispatch = {
        "health": cmd_health,
        "review": cmd_review,
        "benchmark": cmd_benchmark,
        "review-pr": cmd_review_pr,
    }
    dispatch[args.command](args)


if __name__ == "__main__":
    main()
