"""Team plans: the planner's provider allocation, validated and repaired before any code runs.

The planner proposes work packages, each with a provider, the files it owns and its
dependencies. This module never trusts that proposal blindly: it fixes unknown providers,
breaks dependency cycles, and forces packages that share files to run one after another,
so parallel agents never edit the same file at the same time.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from itertools import pairwise

from .providers import TeamSettings
from .utils import slugify

PACKAGE_ROLES = ("code", "tests", "docs")
# Each fenced json block on its own; the body never spans into the next fence
_JSON_BLOCK = re.compile(r"```json[ \t]*\n(.*?)```", re.DOTALL)


@dataclass
class WorkPackage:
    """One unit of work for one provider."""

    id: str
    title: str
    role: str
    provider: str
    files: list[str]
    depends_on: list[str] = field(default_factory=list)
    instructions: str = ""
    why: str = ""


@dataclass
class TeamPlan:
    """A validated allocation: packages in parallel waves, plus the reviewers."""

    packages: list[WorkPackage]
    waves: list[list[WorkPackage]]
    reviewers: dict[str, str]
    notes: list[str]

    @property
    def main_provider(self) -> str:
        """Provider with the most code packages; it fixes follow-up feedback."""
        counts: dict[str, int] = {}
        for pkg in self.packages:
            counts[pkg.provider] = counts.get(pkg.provider, 0) + (2 if pkg.role == "code" else 1)
        return max(counts, key=lambda p: counts[p])

    def summary(self) -> str:
        """Markdown table of the allocation, for logs, dry runs and the handoff."""
        rows = ["| Wave | Package | Role | Provider | Files |", "|---|---|---|---|---|"]
        for number, wave in enumerate(self.waves, 1):
            for pkg in wave:
                files = ", ".join(pkg.files) or "(not declared)"
                rows.append(f"| {number} | {pkg.title} | {pkg.role} | {pkg.provider} | {files} |")
        reviewers = ", ".join(f"{k}: {v}" for k, v in self.reviewers.items())
        text = "\n".join(rows) + f"\n\nReviewers: {reviewers}"
        if self.notes:
            text += "\n\nAdjustments:\n" + "\n".join(f"- {n}" for n in self.notes)
        return text


def extract_allocation(planner_output: str) -> dict[str, object] | None:
    """The last ```json block in the planner output, parsed, or None."""
    for block in reversed(_JSON_BLOCK.findall(planner_output)):
        try:
            data = json.loads(block.strip())
        except json.JSONDecodeError:
            continue
        if isinstance(data, dict):
            return data
    return None


def _overlap(a: list[str], b: list[str]) -> bool:
    # Undeclared files could be anything, so they overlap with everything
    if not a or not b:
        return True
    norm_a = {f.strip("/") for f in a}
    norm_b = {f.strip("/") for f in b}
    for x in norm_a:
        for y in norm_b:
            if x == y or x.startswith(y + "/") or y.startswith(x + "/"):
                return True
    return False


def _pick(settings: TeamSettings, role: str, available: list[str], avoid: str = "") -> str:
    ranked = settings.ranked(role, available)
    for name in ranked:
        if name != avoid:
            return name
    return ranked[0]


def _packages(
    raw: object, settings: TeamSettings, available: list[str], notes: list[str]
) -> list[WorkPackage]:
    packages: list[WorkPackage] = []
    seen: set[str] = set()
    items = raw if isinstance(raw, list) else []
    for index, item in enumerate(items, 1):
        if not isinstance(item, dict):
            continue
        title = str(item.get("title") or f"Package {index}")
        pid = slugify(str(item.get("id") or title), 30)
        while pid in seen:
            pid = f"{pid}-{index}"
        seen.add(pid)
        role = str(item.get("role", "code")).lower()
        if role not in PACKAGE_ROLES:
            notes.append(f"{pid}: unknown role {role!r}, treated as code")
            role = "code"
        provider = str(item.get("provider", "")).lower()
        if provider not in available:
            replacement = _pick(settings, role, available)
            if provider:
                notes.append(f"{pid}: provider {provider!r} unavailable, using {replacement}")
            provider = replacement
        files = [str(f) for f in item.get("files", []) if isinstance(f, str) and f.strip()]
        deps = [str(d) for d in item.get("depends_on", []) if isinstance(d, str)]
        packages.append(
            WorkPackage(
                id=pid,
                title=title,
                role=role,
                provider=provider,
                files=files,
                depends_on=deps,
                instructions=str(item.get("instructions", "")),
                why=str(item.get("why", "")),
            )
        )
    # Resolve dependency ids by original id or slug
    ids = {p.id for p in packages}
    for pkg in packages:
        resolved = [slugify(d, 30) for d in pkg.depends_on]
        missing = [d for d in resolved if d not in ids or d == pkg.id]
        if missing:
            notes.append(f"{pkg.id}: dropped unknown dependencies {', '.join(missing)}")
        pkg.depends_on = [d for d in resolved if d in ids and d != pkg.id]
    return packages


def _single(packages: list[WorkPackage], provider: str, title: str) -> WorkPackage:
    files = sorted({f for p in packages for f in p.files})
    steps = "\n".join(f"- {p.title}: {p.instructions}".rstrip(": ") for p in packages)
    return WorkPackage("all", title, "code", provider, files, [], steps, "single package")


def _waves(packages: list[WorkPackage], notes: list[str]) -> list[list[WorkPackage]] | None:
    """Group packages into waves; packages in one wave share no files. None on a cycle."""
    done: set[str] = set()
    waves: list[list[WorkPackage]] = []
    remaining = list(packages)
    while remaining:
        ready = [p for p in remaining if all(d in done for d in p.depends_on)]
        if not ready:
            return None
        wave: list[WorkPackage] = []
        for pkg in ready:
            clash = next((w for w in wave if _overlap(w.files, pkg.files)), None)
            if clash is None:
                wave.append(pkg)
            else:
                # Same files: run after the clashing package instead of alongside it
                pkg.depends_on.append(clash.id)
                notes.append(f"{pkg.id}: shares files with {clash.id}, runs after it")
        waves.append(wave)
        done |= {p.id for p in wave}
        remaining = [p for p in remaining if p.id not in done]
    return waves


def build_team_plan(
    planner_output: str,
    settings: TeamSettings,
    available: list[str],
    complexity: str,
    title: str,
) -> TeamPlan:
    """Turn planner output into a safe, executable allocation for the available providers."""
    if not available:
        raise ValueError("No agent providers are available")
    notes: list[str] = []
    data = extract_allocation(planner_output) or {}
    if not data:
        notes.append("No valid allocation from the planner; using one package")
    packages = _packages(data.get("packages"), settings, available, notes)

    default_coder = _pick(settings, "code", available)
    if not packages:
        packages = [WorkPackage("all", title, "code", default_coder, [], [], "", "default")]
    elif complexity == "small" and len(packages) > 1:
        notes.append("Small task: merged packages into one to save cost")
        packages = [_single(packages, packages[0].provider, title)]
    elif len(packages) > settings.max_packages:
        keep = settings.max_packages - 1
        tail = packages[keep:]
        notes.append(f"Planner proposed {len(packages)} packages; merged the last {len(tail)}")
        merged = _single(tail, tail[0].provider, "Remaining work")
        merged.id = "rest"
        merged.depends_on = sorted({d for p in tail for d in p.depends_on} - {p.id for p in tail})
        packages = packages[:keep] + [merged]

    waves = _waves(packages, notes)
    if waves is None:
        notes.append("Dependency cycle in the plan; running packages one after another")
        for prev, pkg in pairwise(packages):
            pkg.depends_on = [prev.id]
        packages[0].depends_on = []
        waves = [[p] for p in packages]

    plan = TeamPlan(packages, waves, {}, notes)
    plan.reviewers = _reviewers(
        data.get("reviewers"), settings, available, plan.main_provider, notes
    )
    return plan


def _reviewers(
    raw: object, settings: TeamSettings, available: list[str], author: str, notes: list[str]
) -> dict[str, str]:
    asked = raw if isinstance(raw, dict) else {}
    reviewers: dict[str, str] = {}
    for kind in ("correctness", "quality"):
        name = str(asked.get(kind, "")).lower()
        if name not in available:
            name = _pick(settings, "review", available, avoid=author)
        elif name == author and len(available) > 1:
            # A different provider catches different mistakes than the one that wrote the code
            other = _pick(settings, "review", available, avoid=author)
            notes.append(f"{kind} reviewer changed from {name} to {other} (it wrote the code)")
            name = other
        reviewers[kind] = name
    return reviewers
