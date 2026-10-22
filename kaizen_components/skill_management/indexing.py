"""The generated skills-store index with read-only status and plan and confirmed apply."""

from __future__ import annotations

from kaizen_components.json_text import json_text
from kaizen_components.message_display import Message, attach, capture, exception, text

import collections
import json
import os
import re
from pathlib import Path
from typing import Any
from urllib.parse import quote

from kaizen_components.paths import shown_error
from .core import (
    rollback_suffix,
    SCHEMA_VERSION,
    SkillManagementError,
    atomic_write_bytes,
    atomic_write_text,
    finalize_plan,
    is_directory_link,
    link_target,
    path_text,
    require_confirmation,
    require_plan_clean,
    resolved,
    same_path,
    sha256_bytes,
    sha256_file,
)
from .discovery import iter_skill_dirs
from .validation import parse_frontmatter, validate_skill_package

_STOP_WORDS = {"and", "the", "for", "with", "use", "using", "a", "an", "to", "of", "in", "on", "or"}

# Naming retained for callers that use "authoring index" rather than "store index".

def _index_target_message(path: Path) -> Message | None:
    """Own the fresh refusal without changing the canonical plan diagnostic."""
    if not os.path.lexists(path):
        return None
    if path.is_symlink():
        return text('core.manage.skills.index.target_link', path=capture(path))
    if not path.is_file():
        return text('core.manage.skills.index.target_file', path=capture(path))
    return None
def _index_target_error(path: Path) -> str | None:
    """Keep generated-plan diagnostics canonical and preserve the str-or-None contract."""
    message = _index_target_message(path)
    return None if message is None else message.canonical


def _markdown_inline(value: object) -> str:
    """Collapse and escape untrusted metadata for one Markdown inline field."""
    text = " ".join(str(value or "").split())
    for raw, escaped in (("\\", "\\\\"), ("|", "\\|"), ("`", "\\`"), ("[", "\\["), ("]", "\\]"), ("*", "\\*")):
        text = text.replace(raw, escaped)
    return text
def derive_topic_terms(skill: str | os.PathLike[str]) -> list[str]:
    """Derive covered entities from router children or flat-skill topic keywords."""
    root = resolved(skill)
    children = [child.name for child in iter_skill_dirs(root)]
    if children:
        return children
    terms: collections.Counter[str] = collections.Counter()
    topics = root / "references" / "topics.json"
    if topics.is_file():
        try:
            value = json.loads(topics.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            value = {"topics": []}
        rows = value.get("topics", []) if isinstance(value, dict) else []
        for row in rows if isinstance(rows, list) else []:
            if not isinstance(row, dict):
                continue
            keywords = row.get("keywords", [])
            for keyword in keywords if isinstance(keywords, list) else []:
                term = str(keyword).replace("_", "-").strip().lower()
                if term and term not in _STOP_WORDS and 3 <= len(term) <= 30 and term.count("-") <= 3 and not term.isdigit():
                    terms[term] += 1
    return [term for term, _ in terms.most_common()]
def _authoring_record(skill: Path) -> dict[str, Any]:
    text = (skill / "SKILL.md").read_text(encoding="utf-8")
    frontmatter, _ = parse_frontmatter(text)
    derived = derive_topic_terms(skill)
    description = str(frontmatter.get("description", ""))
    trigger = re.split(r"(?<=[.])\s", description, 1)[0] if description else ""
    return {
        "name": str(frontmatter.get("name", skill.name)),
        "directory": skill.name,
        "description": description,
        "trigger": trigger[:200],
        "topic_terms": derived,
    }
def _master_text_from_records(records: list[dict[str, Any]], intro: str) -> str:
    infos = {str(row["directory"]): row for row in records}
    entity_to_skills: dict[str, set[str]] = collections.defaultdict(set)
    for name, row in infos.items():
        for entity in row["topic_terms"]:
            entity_to_skills[str(entity)].add(name)
    related: dict[str, collections.Counter[str]] = collections.defaultdict(collections.Counter)
    for owners in entity_to_skills.values():
        if len(owners) < 2:
            continue
        for left in owners:
            for right in owners:
                if left != right:
                    related[left][right] += 1
    lines = [
        "# Skills: Master Index",
        "",
        intro,
        "",
        "## Skills",
        "",
        "| Skill | Topics | Trigger |",
        "| --- | --- | --- |",
    ]
    for name in sorted(infos):
        row = infos[name]
        terms = [_markdown_inline(item) for item in row["topic_terms"]]
        topic_text = ", ".join(terms[:8]) + (" …" if len(terms) > 8 else "")
        trigger = _markdown_inline(row["trigger"])
        lines.append(f"| [{_markdown_inline(name)}]({quote(name, safe='-._~')}/SKILL.md) | {topic_text} | {trigger} |")
    lines.extend(["", "## Related skills", "", "Skills that share covered entities:", ""])
    for name in sorted(related):
        ranked = sorted(related[name].items(), key=lambda item: (-item[1], item[0].casefold()))[:6]
        peers = ", ".join(f"{_markdown_inline(peer)} ({count})" for peer, count in ranked)
        lines.append(f"- **{_markdown_inline(name)}** ↔ {peers}")
    if not related:
        lines.append("- (no shared entities across skills)")
    shared = {entity: sorted(owners) for entity, owners in entity_to_skills.items() if len(owners) > 1}
    lines.extend(
        [
            "",
            "## Entity → skill map (shared)",
            "",
            "Entities documented by more than one skill (where to look, and overlaps):",
            "",
            "| Entity | Skills |",
            "| --- | --- |",
        ]
    )
    for entity in sorted(shared):
        lines.append(f"| {_markdown_inline(entity)} | {', '.join(_markdown_inline(name) for name in shared[entity])} |")
    if not shared:
        lines.append("| (none) | |")
    return "\n".join(lines).rstrip() + "\n"
def build_master_text(skills_root: str | os.PathLike[str]) -> str:
    """Build the rich authoring master index used by skill-drafting compatibility shims."""
    root = resolved(skills_root)
    if not root.is_dir():
        raise SkillManagementError(f"skills root does not exist: {path_text(root)}")
    records = [_authoring_record(skill) for skill in iter_skill_dirs(root)]
    intro = "Catalog of every skill in this folder, with the entities/domains each covers and which skills are related. This is a discovery and audit entry point; agents still route via each skill's `description`. Generated by Agent Kaizen's skill manager."
    return _master_text_from_records(records, intro)
def _scan_index_skill_dirs(root: Path) -> tuple[list[Path], list[str], bool]:
    """Enumerate the store root without treating valid package links as escapes."""
    if not root.is_dir():
        return [], [f"skills root does not exist or is not a directory: {path_text(root)}"], False
    try:
        children = sorted(root.iterdir(), key=lambda item: item.name.casefold())
    except OSError as exc:
        return [], [f"cannot enumerate skills root {path_text(root)}: {type(exc).__name__}: {shown_error(exc)}"], False
    candidates: list[Path] = []
    errors: list[str] = []
    seen_names: set[str] = set()
    seen_targets: dict[str, str] = {}
    for child in children:
        if child.name.startswith(".") or child.name in {"INDEX.md", "__pycache__", "node_modules"}:
            continue
        name_key = child.name.casefold()
        if name_key in seen_names:
            errors.append(f"duplicate skill entry name: {child.name}")
            continue
        seen_names.add(name_key)
        if is_directory_link(child):
            target = link_target(child)
            if target is None or not target.is_dir():
                errors.append(f"dangling or unreadable skill package link: {child}")
                continue
        elif child.is_dir():
            try:
                target = child.resolve(strict=True)
            except OSError as exc:
                errors.append(f"cannot resolve skill package {path_text(child)}: {type(exc).__name__}: {shown_error(exc)}")
                continue
        else:
            errors.append(f"unsupported entry in skills root: {child}")
            continue
        skill_md = target / "SKILL.md"
        if not skill_md.is_file():
            errors.append(f"skill package is missing SKILL.md: {child}")
            continue
        try:
            skill_md.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            errors.append(f"cannot read skill package {path_text(child)}: {type(exc).__name__}: {shown_error(exc)}")
            continue
        target_key = os.path.normcase(str(target.resolve(strict=True)))
        prior_name = seen_targets.get(target_key)
        if prior_name is not None:
            errors.append(f"duplicate skill package target: {prior_name} and {child.name} -> {target}")
            continue
        seen_targets[target_key] = child.name
        candidates.append(child)
    return candidates, errors, not errors
def build_store_index_plan(
    skills_root: str | os.PathLike[str],
) -> dict[str, Any]:
    """Plan the store's topic-derived INDEX.md."""
    root = resolved(skills_root)
    errors: list[str] = []
    operations: list[dict[str, Any]] = []
    if not root.is_dir():
        errors.append(f"skills root does not exist: {path_text(root)}")
    skill_dirs, scan_errors, _complete = _scan_index_skill_dirs(root) if root.is_dir() else ([], [], False)
    errors.extend(scan_errors)
    records: list[dict[str, Any]] = []
    diagnostics: list[dict[str, Any]] = []
    package_names: set[str] = set()
    for skill in skill_dirs:
        validation = validate_skill_package(skill)
        if not validation["valid"]:
            diagnostics.append({"skill": skill.name, "errors": list(validation["errors"])})
            errors.append(f"skill `{skill.name}` has unsafe structural failures: " + "; ".join(validation["errors"]))
            continue
        try:
            record = _authoring_record(skill)
        except (OSError, UnicodeDecodeError) as exc:
            errors.append(f"cannot read {path_text(skill / 'SKILL.md')}: {type(exc).__name__}: {shown_error(exc)}")
            continue
        package_name = str(record["name"])
        package_name_key = package_name.casefold()
        if package_name_key in package_names:
            errors.append(f"duplicate package frontmatter name: {package_name}")
            continue
        package_names.add(package_name_key)
        if package_name != skill.name:
            errors.append(f"package frontmatter name does not match the store entry: {package_name} != {skill.name}")
            continue
        records.append(record)
    intro = "Catalog of every skill in this folder, with the entities/domains each covers and which skills are related. This is a discovery and audit entry point; agents still route via each skill's `description`. Generated by Agent Kaizen's skill manager."
    index_text = _master_text_from_records(records, intro)
    index_path = root / "INDEX.md"
    target_error = _index_target_error(index_path)
    if target_error:
        errors.append(target_error)
    before_hash = "" if target_error else sha256_file(index_path)
    after_hash = sha256_bytes(index_text.encode("utf-8"))
    if root.is_dir() and not target_error and before_hash != after_hash:
        operations.append(
            {
                "op": "write_index",
                "path": path_text(index_path),
                "before_sha256": before_hash,
                "after_sha256": after_hash,
                "content": index_text,
                "skill_count": len(records),
                "managed_root": path_text(root),
                "resolved_path": path_text(index_path.resolve(strict=False)),
            }
        )
    operations.sort(key=lambda row: (str(row["path"]).casefold(), str(row["op"])))
    return finalize_plan(
        {
            "schema_version": SCHEMA_VERSION,
            "kind": "skill-store-index",
            "skills_root": path_text(root),
            "index_path": path_text(index_path),
            "skill_count": len(records),
            "current_sha256": before_hash,
            "expected_sha256": after_hash,
            "operations": operations,
            "diagnostics": [
                json.loads(value)
                for value in sorted({json_text(row, sort_keys=True) for row in diagnostics})
            ],
            "errors": sorted(set(errors)),
        }
    )

def apply_store_index_plan(
    skills_root: str | os.PathLike[str],
    confirm_plan: str | None = None,
) -> dict[str, Any]:
    """Recompute, confirm, and apply the store index plan atomically."""
    plan = build_store_index_plan(skills_root)
    require_confirmation(plan, confirm_plan)
    require_plan_clean(plan)
    root = resolved(skills_root)
    originals: list[tuple[Path, bytes | None]] = []
    try:
        for operation in plan["operations"]:
            lexical_path = Path(os.path.abspath(str(operation["path"])))
            if not (lexical_path == root or root in lexical_path.parents):
                raise exception(SkillManagementError, 'core.manage.skills.index.escape', path=capture(lexical_path))
            if operation["op"] == "write_index":
                managed_root = resolved(str(operation.get("managed_root", "")))
                if not same_path(managed_root, root):
                    raise exception(SkillManagementError, 'core.manage.skills.index.root', root=capture(managed_root))
                expected_path = managed_root / "INDEX.md"
                if not same_path(lexical_path, expected_path):
                    raise exception(SkillManagementError, 'core.manage.skills.index.target', path=capture(lexical_path))
                target_error = _index_target_message(lexical_path)
                if target_error:
                    raise attach(SkillManagementError(target_error.canonical), target_error)
                if not same_path(lexical_path.parent.resolve(strict=True), managed_root):
                    raise exception(SkillManagementError, 'core.manage.skills.index.parent', path=capture(lexical_path.parent))
                path = lexical_path
            else:
                path = resolved(lexical_path)
            expected_resolved = operation.get("resolved_path")
            if expected_resolved is not None and path_text(path.resolve(strict=False)) != expected_resolved:
                raise exception(SkillManagementError, 'core.manage.skills.index.package', path=capture(lexical_path))
            before = path.read_bytes() if path.is_file() else None
            current_hash = sha256_bytes(before) if before is not None else ""
            if current_hash != operation["before_sha256"]:
                raise exception(SkillManagementError, 'core.manage.skills.index.input', path=capture(path))
            originals.append((path, before))
            atomic_write_text(path, str(operation["content"]))
            if sha256_file(path) != operation["after_sha256"]:
                raise exception(SkillManagementError, 'core.manage.skills.index.verification', path=capture(path))
    except Exception as exc:
        rollback_errors: list[Message] = []
        for path, before in reversed(originals):
            try:
                if before is None:
                    path.unlink(missing_ok=True)
                else:
                    atomic_write_bytes(path, before)
            except Exception as rollback_exc:
                rollback_errors.append(text('core.manage.skills.index.rollback', path=capture(path), error=capture(rollback_exc)))
        suffix = rollback_suffix(rollback_errors)
        raise exception(SkillManagementError, 'core.manage.skills.index.apply', error=capture(exc), suffix=capture(suffix)) from exc
    return {
        "schema_version": SCHEMA_VERSION,
        "status": "OK",
        "action": "apply",
        "kind": "skill-store-index",
        "plan_sha256": plan["plan_sha256"],
        "applied": len(plan["operations"]),
        "restart_required": bool(plan["operations"]),
        "operations": plan["operations"],
    }

def index_status(skills_root: str | os.PathLike[str]) -> dict[str, Any]:
    """Report whether the store's INDEX.md matches its current skills, from the plan a rebuild would apply."""
    plan = build_store_index_plan(skills_root)
    current, expected = str(plan["current_sha256"]), str(plan["expected_sha256"])
    if plan["errors"]:
        state = "invalid"
    elif not current:
        state = "missing"
    else:
        state = "up_to_date" if current == expected else "stale"
    return {
        "schema_version": SCHEMA_VERSION,
        "skills_root": plan["skills_root"],
        "path": plan["index_path"],
        "status": state,
        "skill_count": plan["skill_count"],
        "current_sha256": current,
        "expected_sha256": expected,
        "diagnostics": plan["diagnostics"],
        "errors": plan["errors"],
    }

build_authoring_index_plan = build_store_index_plan

apply_authoring_index_plan = apply_store_index_plan
