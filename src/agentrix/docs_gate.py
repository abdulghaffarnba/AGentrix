"""Deterministic documentation gate: purpose docstrings and comment style in Python files.

Runs before any LLM reviewer, so missing docs are caught for free.
"""

from __future__ import annotations

import ast
import fnmatch
import io
import re
import tokenize
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

_ENCODING_LINE = re.compile(r"^#.*coding[:=]")


@dataclass(frozen=True)
class DocIssue:
    """One documentation problem at a file and line."""

    path: str
    line: int
    message: str

    def __str__(self) -> str:
        return f"{self.path}:{self.line} {self.message}"


def _has_module_header(source: str, tree: ast.Module) -> bool:
    # A module docstring, or a leading '#' comment after any shebang/encoding line
    if ast.get_docstring(tree):
        return True
    for line in source.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#!") or _ENCODING_LINE.match(stripped):
            continue
        return stripped.startswith("#") and len(stripped.lstrip("# ")) > 3
    return False


def _is_public(name: str) -> bool:
    return not name.startswith("_")


def _is_overload(node: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    return any(
        (isinstance(d, ast.Name) and d.id == "overload")
        or (isinstance(d, ast.Attribute) and d.attr == "overload")
        for d in node.decorator_list
    )


def _missing_docstrings(tree: ast.Module, path: str) -> list[DocIssue]:
    issues: list[DocIssue] = []
    defs = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)

    def visit(body: list[ast.stmt], owner: str) -> None:
        for node in body:
            if not isinstance(node, defs) or not _is_public(node.name):
                continue
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and _is_overload(node):
                continue
            if not ast.get_docstring(node):
                kind = "class" if isinstance(node, ast.ClassDef) else "function"
                issues.append(
                    DocIssue(
                        path,
                        node.lineno,
                        f"public {kind} '{owner}{node.name}' has no purpose docstring",
                    )
                )
            # Methods of public classes are checked too; nested functions are not
            if isinstance(node, ast.ClassDef):
                visit(node.body, f"{node.name}.")

    visit(tree.body, "")
    return issues


def _bad_comments(source: str, path: str, patterns: list[re.Pattern[str]]) -> list[DocIssue]:
    issues: list[DocIssue] = []
    try:
        tokens = list(tokenize.generate_tokens(io.StringIO(source).readline))
    except (tokenize.TokenError, SyntaxError):
        return issues
    for tok in tokens:
        if tok.type == tokenize.COMMENT and any(p.search(tok.string) for p in patterns):
            issues.append(
                DocIssue(path, tok.start[0], "divider-style comment; use a short '#' comment")
            )
    return issues


def check_source(source: str, path: str, forbid_patterns: Iterable[str] = ()) -> list[DocIssue]:
    """Check one Python source string. Empty files pass."""
    if not source.strip():
        return []
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        return [DocIssue(path, exc.lineno or 1, f"cannot parse: {exc.msg}")]

    issues: list[DocIssue] = []
    if not _has_module_header(source, tree):
        issues.append(DocIssue(path, 1, "module has no purpose docstring or header comment"))
    issues += _missing_docstrings(tree, path)
    issues += _bad_comments(source, path, [re.compile(p) for p in forbid_patterns])
    return issues


def check_files(
    root: Path,
    files: Iterable[str],
    exclude: Iterable[str] = (),
    forbid_patterns: Iterable[str] = (),
) -> list[DocIssue]:
    """Check changed .py files under root, skipping excluded globs and deleted files."""
    excluded = tuple(exclude)
    issues: list[DocIssue] = []
    for rel in files:
        if not rel.endswith(".py") or any(fnmatch.fnmatch(rel, g) for g in excluded):
            continue
        path = root / rel
        if path.is_file():
            issues += check_source(path.read_text(encoding="utf-8"), rel, forbid_patterns)
    return issues


def format_issues(issues: list[DocIssue], limit: int = 30) -> str:
    """Render issues as feedback lines for the implementer."""
    lines = [f"- {issue}" for issue in issues[:limit]]
    if len(issues) > limit:
        lines.append(f"- ... and {len(issues) - limit} more")
    return "\n".join(lines)
