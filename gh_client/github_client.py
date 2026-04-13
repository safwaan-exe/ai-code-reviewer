"""
GitHub integration module.
Handles PR fetching, diff parsing, and posting review comments.
"""

from __future__ import annotations

import re
import sys
import importlib
from dataclasses import dataclass, field
from typing import List, Optional, Dict, Any

# Safely import PyGithub even when a local 'github' folder exists in sys.path
def _import_pygithub():
    """Remove local 'github' folder from path temporarily to load the real PyGithub."""
    local_github = None
    for i, p in enumerate(sys.path):
        import os
        if os.path.isdir(os.path.join(p, 'github')) and os.path.isfile(
            os.path.join(p, 'github', 'github_client.py')
        ):
            local_github = sys.path.pop(i)
            break
    try:
        # Force reload from site-packages
        for mod in list(sys.modules.keys()):
            if mod == 'github' or mod.startswith('github.'):
                del sys.modules[mod]
        import github as _pygithub
        return _pygithub
    finally:
        if local_github is not None:
            sys.path.insert(0, local_github)

_pygithub = _import_pygithub()
Github = _pygithub.Github
GithubException = _pygithub.GithubException

from config import config
from logger import get_logger

logger = get_logger(__name__)


# ---------------------------------------------------------------------------
# Data models
# ---------------------------------------------------------------------------

@dataclass
class DiffHunk:
    header: str
    added_lines: List[str] = field(default_factory=list)
    removed_lines: List[str] = field(default_factory=list)
    context_lines: List[str] = field(default_factory=list)
    start_line: int = 0


@dataclass
class FileDiff:
    filename: str
    status: str
    patch: str
    additions: int = 0
    deletions: int = 0
    hunks: List[DiffHunk] = field(default_factory=list)

    @property
    def added_lines(self) -> List[str]:
        return [line for h in self.hunks for line in h.added_lines]

    @property
    def removed_lines(self) -> List[str]:
        return [line for h in self.hunks for line in h.removed_lines]

    @property
    def changed_code(self) -> str:
        return "\n".join(self.added_lines)


@dataclass
class PRInfo:
    number: int
    title: str
    description: str
    author: str
    base_branch: str
    head_branch: str
    repo_full_name: str
    url: str
    file_diffs: List[FileDiff] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Diff parser
# ---------------------------------------------------------------------------

class DiffParser:
    _HUNK_HEADER_RE = re.compile(r"^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@")

    def parse(self, patch: str) -> List[DiffHunk]:
        if not patch:
            return []
        hunks: List[DiffHunk] = []
        current: Optional[DiffHunk] = None
        for raw_line in patch.splitlines():
            m = self._HUNK_HEADER_RE.match(raw_line)
            if m:
                if current:
                    hunks.append(current)
                current = DiffHunk(header=raw_line, start_line=int(m.group(2)))
                continue
            if current is None:
                continue
            if raw_line.startswith("+") and not raw_line.startswith("+++"):
                current.added_lines.append(raw_line[1:])
            elif raw_line.startswith("-") and not raw_line.startswith("---"):
                current.removed_lines.append(raw_line[1:])
            else:
                current.context_lines.append(raw_line.lstrip(" "))
        if current:
            hunks.append(current)
        return hunks


# ---------------------------------------------------------------------------
# GitHub client
# ---------------------------------------------------------------------------

class GitHubClient:
    def __init__(self, token: str = ""):
        token = token or config.github.token
        if not token:
            raise ValueError("GitHub token required. Set GITHUB_TOKEN env var.")
        self._gh = Github(token)
        self._parser = DiffParser()
        logger.info("GitHubClient initialized.")

    def get_pr(self, repo_name: str, pr_number: int) -> PRInfo:
        logger.info("Fetching PR #%d from %s ...", pr_number, repo_name)
        repo = self._gh.get_repo(repo_name)
        pr = repo.get_pull(pr_number)
        file_diffs = self._collect_file_diffs(pr)
        logger.info("Fetched %d files for PR #%d.", len(file_diffs), pr_number)
        return PRInfo(
            number=pr.number,
            title=pr.title,
            description=pr.body or "",
            author=pr.user.login,
            base_branch=pr.base.ref,
            head_branch=pr.head.ref,
            repo_full_name=repo.full_name,
            url=pr.html_url,
            file_diffs=file_diffs,
        )

    def post_review(self, repo_name, pr_number, summary, inline_comments=None):
        if not config.github.post_comments:
            return
        try:
            repo = self._gh.get_repo(repo_name)
            pr = repo.get_pull(pr_number)
            pr.create_issue_comment(summary)
            logger.info("Posted summary comment on PR #%d.", pr_number)
        except GithubException as exc:
            logger.error("Failed to post review: %s", exc)

    def _collect_file_diffs(self, pr) -> List[FileDiff]:
        diffs: List[FileDiff] = []
        files = list(pr.get_files())
        if len(files) > config.github.max_files_per_pr:
            files = files[: config.github.max_files_per_pr]
        for f in files:
            ext = "." + f.filename.rsplit(".", 1)[-1] if "." in f.filename else ""
            if ext not in config.supported_extensions:
                continue
            patch = f.patch or ""
            hunks = self._parser.parse(patch)
            diffs.append(FileDiff(
                filename=f.filename,
                status=f.status,
                patch=patch,
                additions=f.additions,
                deletions=f.deletions,
                hunks=hunks,
            ))
        return diffs
