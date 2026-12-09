"""Hard boundaries enforced in code, independent of what the agent was told."""

from __future__ import annotations

import fnmatch
from collections.abc import Iterable


def protected_hits(files: Iterable[str], patterns: Iterable[str]) -> list[str]:
    """Files that match any protected glob."""
    pats = tuple(patterns)
    return [f for f in files if any(fnmatch.fnmatch(f, p) for p in pats)]


def outside_allowed(files: Iterable[str], allowed: Iterable[str]) -> list[str]:
    """Files that match none of the allowed globs."""
    pats = tuple(allowed)
    return [f for f in files if not any(fnmatch.fnmatch(f, p) for p in pats)]
