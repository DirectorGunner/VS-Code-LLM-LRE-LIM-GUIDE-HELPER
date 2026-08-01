"""Bounded prompt-builder models and support data."""

from skill_package_prompt_base import (
    DEFAULT_BUILD_INTENT,
    DEFAULT_DOC_DEPTH,
    DEFAULT_EXAMPLE_TASKS,
    DEFAULT_FILES,
    DEFAULT_KNOWN_GOTCHAS,
    DEFAULT_MEMORY_FILE_POLICY,
    DEFAULT_NEGATIVE_TRIGGERS,
    DEFAULT_OBSERVATION_METHOD,
    DEFAULT_OUT_OF_SCOPE,
    DEFAULT_PARALLELISM,
    DEFAULT_PRIVACY,
    DEFAULT_QUALITY_RUBRIC,
    DEFAULT_RISK,
    DEFAULT_SKILL_CATEGORY,
    DEFAULT_SKILL_NAME,
    DEFAULT_SKILL_PURPOSE,
    DEFAULT_SKILL_SLUG,
    DEFAULT_SOURCE_LICENSE,
    DEFAULT_SUBAGENT_REVIEW_POLICY,
    DEFAULT_TARGET_AGENTS,
    DEFAULT_TRIGGERS,
    DEFAULT_VERIFICATION,
    DEFAULT_WORKFLOW,
    OrderedDict,
    Path,
    REPO_ROOT,
    dataclass,
    field,
    re,
    urlparse,
)
def _read_canonical_checker(filename: str, *, repo_root: Path | None = None) -> str:
    """Read a bundled checker, or return the fallback instruction embedded in the prompt."""
    path = (repo_root or REPO_ROOT) / ".agents" / "skills" / "skill-drafting" / "scripts" / filename
    try:
        return path.read_text(encoding="utf-8")
    except OSError:
        return "# bundled checker not available in this clone; write the fallback described above."


CANONICAL_CLAUDE_USAGE_CHECKER = _read_canonical_checker("claude_usage_check.py")
CANONICAL_CODEX_USAGE_CHECKER = _read_canonical_checker("codex_usage_check.py")


@dataclass
class SourceEntry:
    """One registered documentation source the LLM must digest into a reference.

    Stored inside RunEntry and serialized (base64-encoded JSON) into the log so
    the registry survives quit/Continue. ``content_path`` (for URL sources)
    optionally points at a pre-fetched local copy; otherwise the generated prompt
    instructs the executing agent to fetch the URL and cache it under AI/work.
    Local sources must exist on disk; URL sources are always usable.
    """

    label: str
    stype: str
    location: str
    priority: str = "medium"
    trust: str = "unverified"
    intended_use: str = ""
    content_path: str = ""
    approx_pages: int = 0

    def is_url(self) -> bool:
        """Return True when the source location is an http/https URL."""
        try:
            parsed = urlparse(self.location.strip())
        except ValueError:
            return False
        return parsed.scheme in {"http", "https"} and bool(parsed.netloc)

    def is_pdf(self) -> bool:
        """Return True when the location points at a PDF (URL or local path)."""
        loc = self.location.strip().lower()
        for sep in ("?", "#"):
            if sep in loc:
                loc = loc.split(sep, 1)[0]
        return loc.endswith(".pdf")

    def is_usable(self) -> bool:
        """Return True when the LLM will have real content to digest.

        URL sources are always usable: the agent that runs the prompt fetches them. Local/path
        sources must exist on disk.
        """
        from skill_package_workflow.basics import local_path_exists

        if self.is_url():
            return True
        return local_path_exists(self.location)

    def content_instruction(self, fetch_dir_abs: str = "") -> str:
        """Return the per-source content-handling line for the generated prompt.

        ``fetch_dir_abs`` is the absolute per-skill fetch cache (``AI/work/<slug>-docs``) where the
        agent saves fetched URL content before digesting.
        """
        from skill_package_workflow.basics import abs_repo_path, local_path_exists

        if self.is_url():
            if self.content_path and local_path_exists(self.content_path):
                return (
                    f"pre-fetched content is at {abs_repo_path(self.content_path)}; digest from there, "
                    "and re-fetch the live URL only to fill gaps"
                )
            target = fetch_dir_abs or "the build's AI/work/<slug>-docs fetch cache"
            return (
                "fetch this URL and follow its relevant in-domain links deeply, save the extracted "
                f"notes under {target}/, then digest from your fetch; never invent content"
            )
        return f"read and digest the local file at {abs_repo_path(self.location)}"

    def to_dict(self) -> "OrderedDict[str, object]":
        """Return an ordered dict of this source for JSON serialization."""
        return OrderedDict(
            (
                ("label", self.label),
                ("stype", self.stype),
                ("location", self.location),
                ("priority", self.priority),
                ("trust", self.trust),
                ("intended_use", self.intended_use),
                ("content_path", self.content_path),
                ("approx_pages", self.approx_pages),
            )
        )

    @classmethod
    def from_dict(cls, data: dict) -> "SourceEntry":
        """Build a SourceEntry from a parsed dict, tolerating missing keys."""
        from skill_package_workflow.basics import _coerce_page_count

        return cls(
            label=str(data.get("label", "")).strip(),
            stype=str(data.get("stype", "note")).strip() or "note",
            location=str(data.get("location", "")).strip(),
            priority=str(data.get("priority", "medium")).strip() or "medium",
            trust=str(data.get("trust", "unverified")).strip() or "unverified",
            intended_use=str(data.get("intended_use", "")).strip(),
            content_path=str(data.get("content_path", "")).strip(),
            approx_pages=_coerce_page_count(data.get("approx_pages", 0)),
        )


@dataclass
class RunEntry:
    """Every per-run answer from one prompt-generation run.

    Kept in the sibling log's RUN HISTORY zone so the r/last command can
    reproduce a previous prompt exactly, without ever storing the generated
    prompt text. The source registry travels with the run as a list of
    SourceEntry objects.
    """

    timestamp: str
    mode: str
    session: str
    target_agents: str
    skill_name: str
    skill_slug: str
    skill_purpose: str
    trigger_conditions: str
    user_workflow: str
    files_to_generate: str
    doc_depth: str
    verification_requirements: str
    privacy_constraints: str
    out_of_scope: str
    risk_level: str
    skill_category: str = DEFAULT_SKILL_CATEGORY
    example_tasks: str = DEFAULT_EXAMPLE_TASKS
    negative_triggers: str = DEFAULT_NEGATIVE_TRIGGERS
    known_gotchas: str = DEFAULT_KNOWN_GOTCHAS
    quality_rubric: str = DEFAULT_QUALITY_RUBRIC
    observation_method: str = DEFAULT_OBSERVATION_METHOD
    source_license: str = DEFAULT_SOURCE_LICENSE
    build_intent: str = DEFAULT_BUILD_INTENT
    parallelism: str = DEFAULT_PARALLELISM
    memory_file_policy: str = DEFAULT_MEMORY_FILE_POLICY
    subagent_review_policy: str = DEFAULT_SUBAGENT_REVIEW_POLICY
    sources: list = field(default_factory=list)


@dataclass
class SessionEntry:
    """One named working context, identified by a short root hash.

    Recorded in the log's SESSIONS zone the moment a New session is chosen, so
    Continue can list and resume it later.
    """

    created: str
    root: str
    name: str


# History line scalar keys, in write order, mapped to RunEntry attributes. The
# structured ``sources`` field is handled separately (base64-encoded JSON).
SCALAR_FIELDS = OrderedDict(
    (
        ("mode", "mode"),
        ("session", "session"),
        ("target", "target_agents"),
        ("name", "skill_name"),
        ("slug", "skill_slug"),
        ("purpose", "skill_purpose"),
        ("category", "skill_category"),
        ("triggers", "trigger_conditions"),
        ("examples", "example_tasks"),
        ("negatives", "negative_triggers"),
        ("workflow", "user_workflow"),
        ("files", "files_to_generate"),
        ("depth", "doc_depth"),
        ("verify", "verification_requirements"),
        ("gotchas", "known_gotchas"),
        ("quality", "quality_rubric"),
        ("observe", "observation_method"),
        ("privacy", "privacy_constraints"),
        ("exclude", "out_of_scope"),
        ("risk", "risk_level"),
        ("license", "source_license"),
        ("intent", "build_intent"),
        ("parallel", "parallelism"),
        ("memory_policy", "memory_file_policy"),
        ("subagent_review", "subagent_review_policy"),
    )
)
ALLOWED_HISTORY_KEYS = set(SCALAR_FIELDS) | {"sources"}

RUN_DEFAULTS = {
    "target_agents": DEFAULT_TARGET_AGENTS,
    "skill_name": DEFAULT_SKILL_NAME,
    "skill_slug": DEFAULT_SKILL_SLUG,
    "skill_purpose": DEFAULT_SKILL_PURPOSE,
    "skill_category": DEFAULT_SKILL_CATEGORY,
    "trigger_conditions": DEFAULT_TRIGGERS,
    "example_tasks": DEFAULT_EXAMPLE_TASKS,
    "negative_triggers": DEFAULT_NEGATIVE_TRIGGERS,
    "user_workflow": DEFAULT_WORKFLOW,
    "files_to_generate": DEFAULT_FILES,
    "doc_depth": DEFAULT_DOC_DEPTH,
    "verification_requirements": DEFAULT_VERIFICATION,
    "known_gotchas": DEFAULT_KNOWN_GOTCHAS,
    "quality_rubric": DEFAULT_QUALITY_RUBRIC,
    "observation_method": DEFAULT_OBSERVATION_METHOD,
    "privacy_constraints": DEFAULT_PRIVACY,
    "out_of_scope": DEFAULT_OUT_OF_SCOPE,
    "risk_level": DEFAULT_RISK,
    "source_license": DEFAULT_SOURCE_LICENSE,
    "build_intent": DEFAULT_BUILD_INTENT,
    "parallelism": DEFAULT_PARALLELISM,
    "memory_file_policy": DEFAULT_MEMORY_FILE_POLICY,
    "subagent_review_policy": DEFAULT_SUBAGENT_REVIEW_POLICY,
}

# Interview fields that must be non-empty before a prompt may be emitted.
REQUIRED_FIELDS = (
    "skill_name",
    "skill_slug",
    "skill_purpose",
    "skill_category",
    "trigger_conditions",
    "example_tasks",
    "negative_triggers",
    "user_workflow",
    "files_to_generate",
    "doc_depth",
    "verification_requirements",
    "known_gotchas",
    "quality_rubric",
    "observation_method",
    "privacy_constraints",
    "out_of_scope",
    "target_agents",
    "risk_level",
    "source_license",
    "build_intent",
    "memory_file_policy",
    "subagent_review_policy",
)

SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


# ---- Small text and IO helpers ----------------------------------------------

__all__ = tuple(name for name in globals() if not name.startswith("__"))
