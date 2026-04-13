"""
LLM-powered code review engine.
Produces structured JSON reviews with issues, categories, and fixes.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import List, Dict, Any, Optional, Set

from llm.ollama_client import OllamaClient
from config import config
from logger import get_logger

logger = get_logger(__name__)


@dataclass
class CodeIssue:
    file: str
    line: str
    category: str
    severity: str
    description: str
    suggestion: str
    fixed_code: str = ""


@dataclass
class ReviewResult:
    issues: List[CodeIssue] = field(default_factory=list)
    raw_response: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "issues": [
                {
                    "file": i.file, "line": i.line, "category": i.category,
                    "severity": i.severity, "description": i.description,
                    "suggestion": i.suggestion, "fixed_code": i.fixed_code,
                }
                for i in self.issues
            ]
        }


REVIEW_SYSTEM_PROMPT = """You are an expert Python code reviewer. Analyze ONLY the exact code shown and return ONLY a JSON object.

REQUIRED OUTPUT FORMAT:
{
  "issues": [
    {
      "file": "filename.py",
      "line": "10",
      "category": "security",
      "severity": "HIGH",
      "description": "Describe the specific problem visible in the code.",
      "suggestion": "Explain how to fix it with a concrete example.",
      "fixed_code": "corrected_line = of_code()"
    }
  ]
}

CATEGORY: security, performance, readability, best_practices, maintainability
SEVERITY: HIGH (security/crashes), MEDIUM (bugs/bad practices), LOW (style)

RULES:
- ONLY report issues you can literally see in the code provided
- Do NOT report issues based on what code "might" do — only what it does
- Do NOT copy phrases from these instructions into your descriptions
- Test files are expected to have test strings — do NOT flag test data as secrets
- If the code is clean, return {"issues": []}
- Output ONLY the JSON object
"""


class ReviewEngine:
    def __init__(self, llm_client: Optional[OllamaClient] = None):
        self.llm = llm_client or OllamaClient()
        logger.info("ReviewEngine initialized.")

    def review_diff(
        self,
        filename: str,
        added_lines: List[str],
        removed_lines: List[str],
        rag_context: str = "",
    ) -> ReviewResult:
        if not added_lines:
            return ReviewResult()

        prompt = self._build_prompt(filename, added_lines, rag_context)
        logger.info("Reviewing diff for: %s (%d added lines)", filename, len(added_lines))

        raw = self.llm.generate_json(prompt, system=REVIEW_SYSTEM_PROMPT)
        result = self._parse_review(raw, filename)
        result.issues = self._verify_issues(result.issues, added_lines, filename)

        logger.info("Found %d valid issues in %s", len(result.issues), filename)
        return result

    def generate_improved_code(self, filename: str, code: str, issues: List[CodeIssue]) -> str:
        if not issues:
            return code
        issues_summary = "\n".join(
            f"- [{i.severity}] {i.category}: {i.description} (line {i.line})"
            for i in issues
        )
        prompt = (
            f"Fix all issues in '{filename}'.\n\n"
            f"ISSUES:\n{issues_summary}\n\n"
            f"CODE:\n```python\n{code}\n```\n\n"
            f"Return ONLY the fixed Python code, no explanations."
        )
        return self.llm.generate(prompt)

    # ------------------------------------------------------------------
    # Prompt builder — kept simple to avoid LLM echoing instructions
    # ------------------------------------------------------------------

    def _build_prompt(self, filename: str, added_lines: List[str], rag_context: str) -> str:
        numbered = "\n".join(f"{i+1:3}: {l}" for i, l in enumerate(added_lines[:200]))
        context_section = ""
        if rag_context:
            trimmed = rag_context[: config.rag.max_context_tokens * 4]
            context_section = f"\nRELEVANT CODEBASE CONTEXT:\n{trimmed}\n"

        return (
            f"Review the following Python code from '{filename}'.\n\n"
            f"CODE (with line numbers):\n```python\n{numbered}\n```\n"
            f"{context_section}\n"
            f"Report only real issues you can see with your own eyes in the code above.\n"
            f"If the code looks clean, return {{\"issues\": []}}.\n\n"
            f"Return ONLY the JSON object."
        )

    # ------------------------------------------------------------------
    # Hallucination filter — verify LLM claims against actual code
    # ------------------------------------------------------------------

    _CLAIM_EVIDENCE: Dict[str, List[str]] = {
        "hardcoded password":   [r'(?:password|passwd|pwd)\s*=\s*["\'][^"\']{3,}["\']'],
        "hardcoded secret":     [r'(?:secret|api_key|token|apikey)\s*=\s*["\'][^"\']{3,}["\']'],
        "hardcoded api":        [r'(?:api_key|apikey|token)\s*=\s*["\'][^"\']{3,}["\']'],
        "hardcoded credential": [r'(?:password|passwd|secret|token|key)\s*=\s*["\'][^"\']{3,}["\']'],
        "sql injection":        [r'(?:SELECT|INSERT|UPDATE|DELETE|WHERE).*?\+|query\s*\+?=\s*["\']'],
        "sql concatenation":    [r'(?:SELECT|INSERT|UPDATE|DELETE|WHERE).*?\+|query\s*\+?=\s*["\']'],
        "pickle":               [r'pickle\.loads?\('],
        "shell=true":           [r'shell\s*=\s*True'],
        "subprocess":           [r'subprocess\.(run|call|check_output|Popen)\(.*shell\s*=\s*True'],
        "mutable global":       [r'^[A-Z_]{3,}\s*=\s*[\[{]'],
        "urlopen":              [r'urlopen\('],
        "bare except":          [r'except\s*:\s*(?:\n\s*pass|\s*pass)'],
    }

    # Descriptions that echo the prompt instructions — always drop these
    _PROMPT_ECHO_PHRASES: Set[str] = {
        "one sentence", "actual hardcoded", "actual pickle", "actual subprocess",
        "actual sql", "look for", "literally present", "problematic code",
    }

    # Generic style observations — never need evidence checking
    _GENERIC_KEYWORDS: Set[str] = {
        "type hint", "missing hint", "readability", "docstring", "naming",
        "unused import", "import order", "whitespace", "line length",
        "comment", "maintainab", "consistent", "format",
    }

    def _verify_issues(
        self, issues: List[CodeIssue], lines: List[str], filename: str
    ) -> List[CodeIssue]:
        is_test_file = "test" in filename.lower()
        code_block = "\n".join(lines)
        verified: List[CodeIssue] = []

        for issue in issues:
            desc_lower = issue.description.lower()

            # Drop issues that are clearly echoing prompt instructions
            if any(phrase in desc_lower for phrase in self._PROMPT_ECHO_PHRASES):
                logger.info("Dropped prompt-echo issue: '%s'", issue.description[:60])
                continue

            # Keep generic style/readability observations without evidence check
            if any(kw in desc_lower for kw in self._GENERIC_KEYWORDS):
                verified.append(issue)
                continue

            # Drop all security issues in test files
            if is_test_file and issue.category == "security":
                logger.info("Dropped security issue in test file: '%s'", issue.description[:55])
                continue

            # For non-security or LOW issues, keep without evidence check
            if issue.category != "security" and issue.severity == "LOW":
                verified.append(issue)
                continue

            # For security/HIGH/MEDIUM: verify evidence is in the code
            matched_claim = None
            for claim_keyword, evidence_patterns in self._CLAIM_EVIDENCE.items():
                if claim_keyword in desc_lower:
                    matched_claim = (claim_keyword, evidence_patterns)
                    break

            if matched_claim is None:
                # Unknown security claim — trust the LLM
                verified.append(issue)
                continue

            claim_keyword, evidence_patterns = matched_claim
            found = any(
                re.search(pat, code_block, re.IGNORECASE | re.MULTILINE)
                for pat in evidence_patterns
            )

            if found:
                verified.append(issue)
            else:
                logger.info(
                    "Dropped hallucinated '%s' issue — not found in code.", claim_keyword
                )

        dropped = len(issues) - len(verified)
        if dropped:
            logger.info("Hallucination filter removed %d issue(s).", dropped)
        return verified

    # ------------------------------------------------------------------
    # Parser
    # ------------------------------------------------------------------

    def _parse_review(self, raw: Dict[str, Any], default_file: str) -> ReviewResult:
        issues: List[CodeIssue] = []
        valid_cats = {"security", "performance", "readability", "best_practices", "maintainability"}
        valid_sevs = {"LOW", "MEDIUM", "HIGH"}

        issues_raw = raw.get("issues", [])
        if isinstance(issues_raw, dict):
            issues_raw = [issues_raw]
        elif not isinstance(issues_raw, list):
            return ReviewResult()

        seen: set = set()

        for item in issues_raw:
            if not isinstance(item, dict):
                continue

            cat = item.get("category", "readability").lower()
            if cat not in valid_cats:
                cat = next((vc for vc in valid_cats if vc in cat), "readability")

            sev = item.get("severity", "LOW").upper()
            if sev not in valid_sevs:
                sev = "LOW"

            desc = str(
                item.get("description") or item.get("issue") or
                item.get("problem") or item.get("detail") or ""
            ).strip()
            if len(desc) < 10:
                continue

            sugg = str(
                item.get("suggestion") or item.get("fix") or
                item.get("recommendation") or ""
            ).strip()
            if len(sugg) < 5:
                sugg = "Review and fix this issue."

            code = str(
                item.get("fixed_code") or item.get("fix_code") or
                item.get("corrected_code") or ""
            ).strip()

            line_clean = self._clean_line(item.get("line"))
            key = (desc.lower()[:50], line_clean)
            if key in seen:
                continue
            seen.add(key)

            issues.append(CodeIssue(
                file=self._clean_file(item.get("file"), default_file),
                line=line_clean,
                category=cat,
                severity=sev,
                description=desc,
                suggestion=sugg,
                fixed_code=code,
            ))

        return ReviewResult(issues=issues, raw_response=raw)

    @staticmethod
    def _clean_line(raw: Any) -> str:
        s = str(raw).strip() if raw is not None else "1"
        if re.fullmatch(r"\d+(-\d+)?", s):
            return s
        m = re.search(r"\d+(?:-\d+)?", s)
        return m.group(0) if m else "1"

    @staticmethod
    def _clean_file(raw: Any, default: str) -> str:
        if not raw:
            return default
        s = str(raw).strip().lstrip("[]()'\"").rstrip("[]()'\"")
        return s if (s and len(s) < 200 and "\n" not in s) else default