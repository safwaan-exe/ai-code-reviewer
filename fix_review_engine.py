"""
Run this script once from your ai_code_reviewer folder to patch review_engine.py:
  python fix_review_engine.py
"""
import os, sys

target = os.path.join(os.path.dirname(__file__), "llm", "review_engine.py")

NEW_CONTENT = '''"""
LLM-powered code review engine.
Produces structured JSON reviews with issues, categories, and fixes.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import List, Dict, Any, Optional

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


REVIEW_SYSTEM_PROMPT = """You are an expert Python code reviewer. Return ONLY a JSON object.

REQUIRED FORMAT:
{
  "issues": [
    {
      "file": "filename.py",
      "line": "10",
      "category": "security",
      "severity": "HIGH",
      "description": "Hardcoded password exposes credentials in source code.",
      "suggestion": "Use environment variables: os.getenv(\'DB_PASSWORD\')",
      "fixed_code": "DB_PASSWORD = os.getenv(\'DB_PASSWORD\')"
    }
  ]
}

CATEGORY: security, performance, readability, best_practices, maintainability
SEVERITY: HIGH (security/crashes), MEDIUM (bugs/bad practices), LOW (style)

Rules:
- ONE issue object per problem
- Fill ALL 7 fields — never leave description or suggestion empty
- Return {"issues": []} if code is clean
- Output ONLY the JSON object, no markdown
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
        logger.debug("Raw LLM response: %s", raw)
        result = self._parse_review(raw, filename)
        logger.info("Found %d valid issues in %s", len(result.issues), filename)
        return result

    def generate_improved_code(self, filename: str, code: str, issues: List[CodeIssue]) -> str:
        if not issues:
            return code
        issues_summary = "\\n".join(
            f"- [{i.severity}] {i.category}: {i.description} (line {i.line})"
            for i in issues
        )
        prompt = (
            f"You are an expert Python developer. Fix all issues in \'{filename}\'.\\n\\n"
            f"ISSUES:\\n{issues_summary}\\n\\n"
            f"CODE:\\n```python\\n{code}\\n```\\n\\n"
            f"Return ONLY the fixed code, no explanations."
        )
        logger.info("Generating improved code for %s ...", filename)
        return self.llm.generate(prompt)

    def _build_prompt(self, filename: str, added_lines: List[str], rag_context: str) -> str:
        numbered = "\\n".join(f"{i+1:3}: {l}" for i, l in enumerate(added_lines[:200]))
        context_section = ""
        if rag_context:
            trimmed = rag_context[: config.rag.max_context_tokens * 4]
            context_section = f"\\nRELEVANT CONTEXT:\\n{trimmed}\\n"
        return (
            f"Review every line of \\'{filename}\\' for security and quality issues.\\n\\n"
            f"CODE (with line numbers):\\n```python\\n{numbered}\\n```\\n"
            f"{context_section}\\n"
            f"INSTRUCTIONS:\\n"
            f"- ONE separate issue object per problem\\n"
            f"- Fill in ALL 7 fields for every issue\\n"
            f"- line: number like \\"14\\" or range like \\"14-16\\"\\n"
            f"- description: what is wrong and why\\n"
            f"- suggestion: concrete fix with example\\n"
            f"- fixed_code: corrected line(s)\\n\\n"
            f"FIND THESE PATTERNS:\\n"
            f"- Hardcoded passwords/API keys -> HIGH security\\n"
            f"- SQL string concatenation -> HIGH security (SQL injection)\\n"
            f"- pickle.load() on untrusted data -> HIGH security\\n"
            f"- subprocess shell=True with user input -> HIGH security\\n"
            f"- urllib.request.urlopen no timeout -> MEDIUM performance\\n"
            f"- Bare except clauses -> MEDIUM best_practices\\n"
            f"- Returning mutable internal state -> LOW maintainability\\n"
            f"- Missing type hints -> LOW readability\\n\\n"
            f"Return ONLY valid JSON."
        )

    def _parse_review(self, raw: Dict[str, Any], default_file: str) -> ReviewResult:
        issues: List[CodeIssue] = []
        valid_cats = {"security", "performance", "readability", "best_practices", "maintainability"}
        valid_sevs = {"LOW", "MEDIUM", "HIGH"}

        for item in raw.get("issues", []):
            cat = item.get("category", "readability").lower()
            if cat not in valid_cats:
                cat = next((vc for vc in valid_cats if vc in cat), "readability")

            sev = item.get("severity", "LOW").upper()
            if sev not in valid_sevs:
                sev = "LOW"

            desc = str(
                item.get("description") or item.get("issue") or item.get("problem")
                or item.get("detail") or item.get("message") or item.get("text") or ""
            ).strip()

            sugg = str(
                item.get("suggestion") or item.get("fix") or item.get("recommendation")
                or item.get("solution") or item.get("remediation") or item.get("how_to_fix") or ""
            ).strip()

            code = str(
                item.get("fixed_code") or item.get("fix_code") or item.get("corrected_code")
                or item.get("improved_code") or item.get("code_fix") or ""
            ).strip()

            if len(desc) < 10:
                logger.debug("Skipping issue with empty description: %s", item)
                continue

            issues.append(CodeIssue(
                file=self._clean_file(item.get("file"), default_file),
                line=self._clean_line(item.get("line")),
                category=cat, severity=sev,
                description=desc, suggestion=sugg, fixed_code=code,
            ))

        return ReviewResult(issues=issues, raw_response=raw)

    @staticmethod
    def _clean_line(raw: Any) -> str:
        s = str(raw).strip() if raw is not None else "?"
        if re.fullmatch(r"\\d+(-\\d+)?", s):
            return s
        m = re.search(r"\\[?(\\d+(?:-\\d+)?)\\]?", s)
        return m.group(1) if m else "?"

    @staticmethod
    def _clean_file(raw: Any, default: str) -> str:
        if not raw:
            return default
        s = str(raw).strip().lstrip("[]()\\'\\\"").rstrip("[]()\\'\\\"")
        return s if (s and len(s) < 200 and "\\n" not in s and s != "None") else default
'''

with open(target, "w", encoding="utf-8") as f:
    f.write(NEW_CONTENT)

# Verify
import ast
ast.parse(NEW_CONTENT)
print(f"✅ Successfully patched: {target}")
