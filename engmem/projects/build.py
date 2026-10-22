"""Build the project register from a folder of project documents. No AI.

Two layouts are recognised:
- one sub-folder per project:   DBR/Citizen School/report.pdf
- a project tag in the name:    inputs/[Citizen School] report.pdf
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from pathlib import Path

from engmem.projects.passages import add_passages
from engmem.projects.reader import SUPPORTED, read_document
from engmem.projects.rules import extract_facts, file_facts, name_facts
from engmem.projects.store import ProjectStore

_TAG = re.compile(r"^\[([^\]]+)\]\s*")


@dataclass
class ProjectBuildReport:
    projects: dict[str, list[str]] = field(default_factory=dict)  # name -> files
    facts: dict[str, int] = field(default_factory=dict)  # name -> fact count
    skipped: list[str] = field(default_factory=list)


def slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def aliases_for(name: str) -> list[str]:
    base = name.lower()
    out = {base, base.replace("-", " "), base.replace("-", "").replace(" ", "")}
    words = re.findall(r"[a-z0-9]+", base)
    if words and len(words[0]) >= 3:
        out.add(words[0])  # 'citizen', 'dhc', 'gurugram'
    return sorted(out)


def group_by_project(root: str | Path) -> tuple[dict[str, list[Path]], list[str]]:
    root = Path(root)
    groups: dict[str, list[Path]] = {}
    skipped: list[str] = []
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        if path.suffix.lower() not in SUPPORTED or "__parsed__" in path.parts:
            skipped.append(str(path))
            continue
        tag = _TAG.match(path.name)
        if tag:
            name = tag.group(1).strip()
        elif path.parent != root:
            name = path.relative_to(root).parts[0]
        else:
            skipped.append(str(path))  # no way to tell which project it belongs to
            continue
        groups.setdefault(name, []).append(path)
    return groups, skipped


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build_projects(store: ProjectStore, root: str | Path) -> ProjectBuildReport:
    groups, skipped = group_by_project(root)
    report = ProjectBuildReport(skipped=skipped)
    # Same project name in different letter case (H-VILLAS / H-Villas) is one project.
    merged: dict[str, tuple[str, list[Path]]] = {}
    for name, paths in groups.items():
        key = slug(name)
        display, existing = merged.get(key, (name, []))
        merged[key] = (display, existing + paths)

    for project_id, (name, paths) in merged.items():
        store.reset_project(project_id, name, aliases_for(name))
        count = 0
        read = {p: read_document(p) for p in paths}
        seen_pages: set[str] = set()
        kept: list[Path] = []
        # Largest documents first; a file whose pages all appear in an earlier
        # one (a page-range split of the same report) adds nothing.
        for path in sorted(paths, key=lambda p: -len(read[p])):
            pages = {
                hashlib.sha1(u.text.encode()).hexdigest()
                for u in read[path]
                if u.text.strip()
            }
            if pages and pages <= seen_pages:
                report.skipped.append(
                    f"{path} (pages already in another file of {name})"
                )
                continue
            seen_pages |= pages
            kept.append(path)
        for path in kept:
            units = read[path]
            facts = (
                extract_facts(units)
                + file_facts(str(path))
                + name_facts(name, str(path))
            )
            store.add_doc(project_id, str(path), _sha256(path), len(units))
            store.add_facts(project_id, facts)
            add_passages(store.conn, project_id, str(path), units)
            count += len(facts)
        report.projects[name] = [str(p) for p in kept]
        report.facts[name] = count
    store.commit()
    return report
