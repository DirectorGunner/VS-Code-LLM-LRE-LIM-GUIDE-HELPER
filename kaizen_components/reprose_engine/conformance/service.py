"""Service: the conformance operations of one campaign, over the campaign database and its conformance artifacts.

The engine's campaign command and the monitor's conformance page act through these functions. ``start`` begins
conformance without waiting for authoring: in one transaction the author tasks no worker holds are skipped and, once
no author task is left unfinished, the audit task is queued. The steps are tasks that controllers' workers claim
(``pipeline``). ``status`` reads the steps' task counts and the conditions of the latest artifacts, ``outputs`` and
``output`` inspect the latest candidate, ``evidence``, ``import_evidence`` and ``capture_evidence`` read and add the
files and pages a content repair may cite, and ``preview``, ``approve`` and ``deploy`` show, approve and run the deploy
tasks for one target root (``deployment``).

Evidence enters only here, as a file the caller imports or a page fetched from a URL the caller lists; nothing else is
fetched. Each item's bytes are kept in ``evidence/`` and its entry in the sealed ``evidence/index.json``: its ID, kind,
URL or locator, retrieval time, SHA-256, size, media type, stored file and the text excerpt a repair request shows.
The index is read by its digest alone, so evidence stays usable after the engine changes, and it is written while the
campaign database's write lock is held, so two writers never lose an item.
"""

import difflib
import http.client
import re
import urllib.request
from collections import Counter
from datetime import datetime, timezone
from html.parser import HTMLParser
from urllib.parse import urlsplit

from kaizen_components.paths import shown_error, shown_path

from . import deployment, source_guard
from . import tasks as plans
from .contracts import Failure, checked, lf, load_json, require, seal, sealed, sha
from .identity import current
from .inventory import source_bytes
from .paths import artifacts, no_links, within, write_bytes, write_json
from .render import PLACED

# The kinds of the conformance steps and of the deployment's tasks.
STEPS = ("audit", "decompose", "repair", "prepare", "review", "stage", "deploy")
# The set-aside tasks status names.
SHOWN = 20
INDEX = "evidence/index.json"
# The largest file or page evidence keeps, in bytes, and the excerpt of its text a repair request shows, in characters.
EVIDENCE_BYTES = 8 * 1024 * 1024
EXCERPT = 65536
URL_CHARACTERS = 2000
FETCH_SECONDS = 30
# Evidence is added while conformance can still cite it.
EVIDENCE_STAGES = ("authoring", "conforming")
HTML_TYPES = ("text/html", "application/xhtml+xml")
TEXT_TYPES = ("application/json", "application/xml", "application/javascript", "application/yaml", "application/x-yaml",
              "application/toml")
HTML_SUFFIXES = (".html", ".htm", ".xhtml")
ROUND = re.compile(r"round-([1-9][0-9]*)(?:/|$)")
SUFFIX = re.compile(r"\.[A-Za-z0-9]{1,10}")

# Approval and deployment belong to the deployment module; the service offers them beside the other operations.
approve = deployment.approve
deploy = deployment.deploy


def _campaign(campaign_id, path):
    """The campaign's row in the campaign database, refused when it is not registered."""

    from ..database import campaigns
    row = campaigns.get(campaign_id, path=path)
    if row is None:
        raise Failure("campaign", f"{campaign_id} is not a registered campaign")
    return row


def _artifact(folder, name, kind):
    """One sealed artifact, whichever implementation made it, or None when no step has written it."""

    file = folder / name
    return sealed(load_json(file), kind) if file.is_file() else None


def _required(folder, name, kind):
    value = _artifact(folder, name, kind)
    if value is None:
        raise Failure("artifact_missing", f"{kind}: {shown_path(folder / name)}")
    return value


def start(campaign_id, *, path=None):
    """Start conformance of one campaign now: skip its author tasks no worker holds, and queue the audit task once
    no author task is left unfinished; a held author task finishes first and its finish queues the audit. Returns
    how many author tasks were skipped, how many are still held, whether the audit task exists, and the stage."""

    from ..database import tasks
    from .current_state import adjust
    _campaign(campaign_id, path)
    adjusted = adjust(campaign_id, resume=True, path=path)
    started = tasks.start_conformance(campaign_id, path=path)
    return {**started, "stage": _campaign(campaign_id, path)["stage"],
            **({"adjusted": adjusted} if adjusted else {})}


def _findings(found):
    return {"findings": len(found), "codes": dict(sorted(Counter(item["code"] for item in found).items()))}


def status(campaign_id, *, path=None):
    """One campaign's conformance standing: its stage, the latest round, each step's task counts by state, the
    set-aside steps with their refusals, the conditions of the latest audit, verification, review and deployment,
    the approval and the number of evidence items. An artifact another implementation made shows ``stale``."""

    from ..database import tasks
    row = _campaign(campaign_id, path)
    counts = {kind: {state: 0 for state in tasks.STATES} for kind in STEPS}
    for kinds in tasks.counts(campaign_id, path=path)["by_shard"].values():
        for kind, states in kinds.items():
            for state, number in states.items():
                if kind in counts:
                    counts[kind][state] += number
    rounds = [int(found.group(1)) for task in tasks.listing(campaign_id, kinds=STEPS[1:5], path=path)
              if (found := ROUND.match(task.subject))]
    aside = tasks.listing(campaign_id, kinds=STEPS, states=("set_aside",), path=path)
    folder, now = artifacts(campaign_id), current()
    audit = _artifact(folder, "audit.json", "audit")
    verification = _artifact(folder, "verification.json", "verification")
    reviewed = _artifact(folder, "review.json", "review")
    deployed = _artifact(folder, deployment.DEPLOYMENT, "deployment")
    return {
        "campaign_id": campaign_id, "stage": row["stage"], "round": max(rounds, default=None), "tasks": counts,
        "set_aside": [{"kind": task.kind, "subject": task.subject,
                       "rejection": task.detail.get("rejection") if isinstance(task.detail, dict) else None}
                      for task in aside[:SHOWN]],
        "set_aside_count": len(aside),
        "audit": None if audit is None else {**_findings(audit["findings"]), "stale": audit["implementation"] != now},
        "verification": None if verification is None else {
            "condition": verification["condition"], **_findings(verification["findings"]),
            "stale": verification["implementation"] != now},
        "review": None if reviewed is None else {
            "condition": reviewed["condition"], "round": reviewed["round"], "decisions": len(reviewed["decisions"]),
            "rejected": sum(decision["result"] == "rejected" for decision in reviewed["decisions"]),
            "stale": reviewed["implementation"] != now},
        "approval": row["approval"],
        "deployment": None if deployed is None else {
            "condition": deployed["condition"],
            "skipped": sum(isinstance(item, dict) and item.get("outcome") == "skipped"
                           for item in deployed["outcomes"]),
            "differences": len(deployed["differences"])},
        "evidence": len(_items(folder)),
    }


def _sources(record):
    """The source files one candidate file was placed from, in the order it places them."""

    if record["role"] == "file":
        return [record["source"]]
    return list(dict.fromkeys(piece["source"] for piece in record["segments"] if piece["role"] in PLACED))


def _verified(folder, candidate):
    """The findings of the verification of exactly this candidate, or none."""

    verification = _artifact(folder, "verification.json", "verification")
    if verification is None or verification["candidate_digest"] != candidate["digest"]:
        return []
    return verification["findings"]


def outputs(campaign_id, *, path=None):
    """The latest candidate's files: each path with its role, change classes, lines, size, sources and the number of
    findings the verification of this candidate made about it, and whether another implementation made it."""

    _campaign(campaign_id, path)
    folder = artifacts(campaign_id)
    candidate = _required(folder, "candidate.json", "candidate")
    found = Counter(item["path"] for item in _verified(folder, candidate))
    return {"campaign_id": campaign_id, "candidate_digest": candidate["digest"],
            "stale": candidate["implementation"] != current(),
            "outputs": [{"path": record["path"], "role": record["role"], "changes": record["changes"],
                         "lines": record["lines"], "size": record["size"], "sources": _sources(record),
                         "findings": found[record["path"]]} for record in candidate["outputs"]]}


def output(campaign_id, rel, *, path=None):
    """One file of the latest candidate: its record, the verification findings about it, its text and a unified diff
    from the source bytes its units were placed from to its text. A file that is not UTF-8 text shows no text, and
    only a Markdown file placed from units shows a diff."""

    _campaign(campaign_id, path)
    folder = artifacts(campaign_id)
    candidate = _required(folder, "candidate.json", "candidate")
    record = next((item for item in candidate["outputs"] if item["path"] == rel), None)
    if record is None:
        raise Failure("output", f"{rel} is not a file of the candidate")
    file = within(folder / deployment.STAGED, rel)
    raw = file.read_bytes() if file.is_file() else None
    if raw is None or sha(raw) != record["sha256"]:
        raise Failure("staged_changed", f"the staged {rel} differs from the candidate")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        text = None
    diff = None
    if record["role"] == "markdown" and text is not None:
        inventory = _required(folder, "inventory.json", "inventory")
        require(inventory["digest"] == candidate["inventory_digest"], "stale", "the candidate is of another inventory")
        sources = {source["path"]: source for source in inventory["sources"]}
        ranges = dict.fromkeys((piece["source"], piece["start"], piece["end"]) for piece in record["segments"]
                               if piece["role"] in PLACED)
        before = "".join(lf(source_bytes(sources[source])[start:end]).decode("utf-8", errors="replace")
                         for source, start, end in ranges)
        diff = "".join(difflib.unified_diff(before.splitlines(keepends=True), text.splitlines(keepends=True),
                                            fromfile="sources", tofile=rel))
    return {"campaign_id": campaign_id, "path": rel, "role": record["role"], "summary": record["summary"],
            "changes": record["changes"], "lines": record["lines"], "sha256": record["sha256"],
            "sources": _sources(record), "segments": record["segments"],
            "findings": [item for item in _verified(folder, candidate) if item["path"] == rel], "text": text,
            "diff": diff}


def preview(campaign_id, target, *, path=None):
    """The deploy tasks an approval for one target root would create, without approving: each file's path and
    action, and the counts by action. It reads and checks what the approval does but the staged tree, which the
    approval checks."""

    row = _campaign(campaign_id, path)
    require(row["stage"] == "review", "stage", f"{campaign_id} is {row['stage']}, not review")
    folder = artifacts(campaign_id)
    candidate = checked(_required(folder, "candidate.json", "candidate"), "candidate")
    verification = checked(_required(folder, "verification.json", "verification"), "verification")
    reviewed = checked(_required(folder, "review.json", "review"), "review")
    root = no_links(target)
    source_guard.check([root], path=path)
    plan = plans.plan(candidate, verification, reviewed, root)
    return {"campaign_id": campaign_id, "target": plan["target"],
            "tasks": [{"path": item["path"], "action": item["action"]} for item in plan["tasks"]],
            "counts": {action: sum(item["action"] == action for item in plan["tasks"]) for action in plans.ACTIONS}}


def _items(folder):
    file = folder / INDEX
    return sealed(load_json(file), "evidence_index")["items"] if file.is_file() else []


def evidence(campaign_id):
    """The evidence items of one campaign, in ID order, each with the excerpt a repair request shows."""

    return _items(artifacts(campaign_id))


def _evidence_stage(campaign_id, path):
    stage = _campaign(campaign_id, path)["stage"]
    require(stage in EVIDENCE_STAGES, "stage", f"{campaign_id} is {stage}; evidence is added while authoring or "
            "conforming")


class _PageText(HTMLParser):
    """The readable text of an HTML page: script, style and template content left out, block elements on lines of
    their own, and whitespace runs collapsed outside preformatted text."""

    HIDDEN = frozenset(("script", "style", "noscript", "template"))
    BLOCKS = frozenset(("address", "article", "aside", "blockquote", "br", "dd", "div", "dl", "dt", "figcaption",
                        "figure", "footer", "h1", "h2", "h3", "h4", "h5", "h6", "header", "hr", "li", "main", "nav",
                        "ol", "p", "pre", "section", "table", "title", "tr", "ul"))

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts, self.hidden, self.preformatted = [], 0, 0

    def _tag(self, tag, step):
        if tag in self.HIDDEN:
            self.hidden = max(0, self.hidden + step)
        elif tag == "pre":
            self.preformatted = max(0, self.preformatted + step)
        if tag in self.BLOCKS:
            self.parts.append("\n")
        elif step < 0 and tag in ("td", "th"):
            self.parts.append(" ")

    def handle_starttag(self, tag, attrs):
        self._tag(tag, 1)

    def handle_endtag(self, tag):
        self._tag(tag, -1)

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data if self.preformatted else re.sub(r"\s+", " ", data))

    def text(self):
        kept = "\n".join(line.rstrip() for line in "".join(self.parts).split("\n"))
        return re.sub(r"\n{3,}", "\n\n", kept).strip("\n") + "\n"


def _text(decoded, html):
    """A page's or file's text with LF line endings, an HTML page read as its text."""

    decoded = decoded.replace("\r\n", "\n").replace("\r", "\n")
    if not html:
        return decoded
    reader = _PageText()
    reader.feed(decoded)
    reader.close()
    return reader.text()


def _store(campaign_id, kind, raw, text, media_type, suffix, *, url=None, locator=None, path=None):
    """Add one item to a campaign's evidence while the campaign database's write lock is held, or find the item that
    already holds the same bytes from the same URL or file. Returns the item and whether it was added."""

    from ..database import records
    from ..database.connection import transaction
    folder, digest = artifacts(campaign_id), sha(raw)
    with transaction(path) as connection:
        items = _items(folder)
        for item in items:
            if (item["sha256"], item["url"], item["locator"]) == (digest, url, locator):
                return item, False
        identifier = f"e{len(items) + 1}"
        name = f"evidence/{identifier}{suffix}"
        write_bytes(within(folder, name), raw)
        item = {"id": identifier, "kind": kind, "url": url, "locator": locator,
                "retrieved_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "sha256": digest,
                "size": len(raw), "media_type": media_type, "file": name, "characters": len(text),
                "excerpt": text[:EXCERPT]}
        write_json(folder / INDEX, seal("evidence_index", items=[*items, item]))
        records.add_event(connection, campaign_id, "evidence-added",
                          {key: item[key] for key in ("id", "kind", "url", "locator", "sha256", "size")})
    return item, True


def _shown(item):
    return {key: value for key, value in item.items() if key != "excerpt"}


def import_evidence(campaign_id, file, *, path=None):
    """Keep one UTF-8 text file, an HTML file read as its text, as evidence a content repair may cite. Returns the
    item without its excerpt and whether it was added; the same bytes from the same file are kept once."""

    _evidence_stage(campaign_id, path)
    source = no_links(file)
    require(source.is_file(), "evidence_file", f"{shown_path(source)} is not a file")
    require(source.stat().st_size <= EVIDENCE_BYTES, "evidence_size",
            f"{shown_path(source)} is over {EVIDENCE_BYTES} bytes")
    raw = source.read_bytes()
    require(len(raw) <= EVIDENCE_BYTES, "evidence_size", f"{shown_path(source)} is over {EVIDENCE_BYTES} bytes")
    try:
        decoded = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise Failure("evidence_text", f"{shown_path(source)} is not UTF-8 text") from exc
    html = source.suffix.lower() in HTML_SUFFIXES
    item, added = _store(campaign_id, "file", raw, _text(decoded, html), "text/html" if html else "text/plain",
                         source.suffix if SUFFIX.fullmatch(source.suffix) else "", locator=shown_path(source),
                         path=path)
    return {"campaign_id": campaign_id, "added": added, "item": _shown(item)}


def _fetch(url):
    """A page's bytes, media type and charset, read through http and https only and to one byte past the bound. Any
    other scheme, a redirect's included, meets the handler that refuses unknown URL types."""

    opener = urllib.request.OpenerDirector()
    for handler in (urllib.request.ProxyHandler, urllib.request.UnknownHandler, urllib.request.HTTPHandler,
                    urllib.request.HTTPSHandler, urllib.request.HTTPRedirectHandler,
                    urllib.request.HTTPDefaultErrorHandler, urllib.request.HTTPErrorProcessor):
        opener.add_handler(handler())
    request = urllib.request.Request(url, headers={"User-Agent": "reprose-engine-evidence"})
    with opener.open(request, timeout=FETCH_SECONDS) as response:
        require(urlsplit(response.geturl()).scheme in ("http", "https"), "evidence_url", response.geturl())
        return (response.read(EVIDENCE_BYTES + 1), response.headers.get_content_type(),
                response.headers.get_content_charset())


def capture_evidence(campaign_id, urls, *, path=None, fetch=None, should_stop=None):
    """Fetch each listed http or https URL once and keep its text page as evidence a content repair may cite.
    ``fetch`` gives a URL's bytes, media type and charset. ``should_stop``, when given, is asked before each page,
    and a true answer leaves that page and the later ones unfetched. Returns each item kept, without its excerpt,
    with whether it was added, each URL that failed with its error and each URL left unfetched; nothing else is
    fetched."""

    _evidence_stage(campaign_id, path)
    require(isinstance(urls, (list, tuple)) and bool(urls) and all(isinstance(url, str) for url in urls),
            "evidence_url", "evidence capture lists one URL or more")
    for url in urls:
        parts = urlsplit(url)
        require(len(url) <= URL_CHARACTERS and parts.scheme in ("http", "https") and bool(parts.netloc),
                "evidence_url", url[:200])
    require(should_stop is None or callable(should_stop), "evidence_stop", "should_stop is None or a callable")
    listed = list(dict.fromkeys(urls))
    kept, failed, unfetched = [], [], []
    for index, url in enumerate(listed):
        if should_stop is not None and should_stop():
            unfetched = listed[index:]
            break
        try:
            raw, media_type, charset = (fetch or _fetch)(url)
            require(len(raw) <= EVIDENCE_BYTES, "evidence_size", f"{url} is over {EVIDENCE_BYTES} bytes")
            html = media_type in HTML_TYPES
            require(html or media_type.startswith("text/") or media_type in TEXT_TYPES, "evidence_text",
                    f"{url} is {media_type}, not a text page")
            try:
                decoded = raw.decode(charset or "utf-8", errors="replace")
            except LookupError:
                decoded = raw.decode("utf-8", errors="replace")
        except (OSError, ValueError, http.client.HTTPException) as exc:
            failed.append({"url": url, "error": shown_error(exc)[:400]})
            continue
        item, added = _store(campaign_id, "page", raw, _text(decoded, html), media_type, ".html" if html else ".txt",
                             url=url, path=path)
        kept.append({"added": added, "item": _shown(item)})
    return {"campaign_id": campaign_id, "items": kept, "failed": failed, "unfetched": unfetched}
