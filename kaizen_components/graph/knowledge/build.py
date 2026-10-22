"""Rebuild and reconcile of the knowledge graph store and page. A rebuild extracts the newest commits of the retained
window and the working tree; a reconcile retains every commit revision the store already holds that the repository still
has, adds the commits of the window it lacks, reads each commit whose stored frame the same extractor made from the
store and extracts every other one when Git is available (frames.py). Both always extract the working tree, and both
store every commit's frame. An unavailable
history provider preserves the store's existing commit payload and accounting while refreshing the current folder
through the supplied source policy. Retained frames are labelled previously stored and unverified. Both order new commits by
ancestry, a merge after both of its parents, with HEAD last as the newest, and never by committer time (select_commits).
Both write a candidate store under the runtime staging directory, prove it reloads to the payload it was written from,
render the page candidate and prove it embeds that payload, and only then publish (publish.py): the store is installed
by one rename with the retained test rows carried over, the page replaced and the build registered, each live step
checked, with copies of the earlier store and page kept in the store's recovery directory until the publication is
verified. A page select finds missing or failing its check is rendered again from the store and published alone the same
way under the build lock (restore_page). A failure before the first live change touches nothing; a later failure puts
the earlier artifacts back and checks them, or reports an inconsistent state and names the copies it could not put back.
The staging cleanup that ends every build never raises: its failures are reported beside the build's outcome. A Git
history failure is reported separately and never drops a stored commit, and a node whose
version probe fails or does not finish in time leaves the compiler unavailable with that reason, so TypeScript files
fall back to the line patterns."""
import shutil
import subprocess
import time
from pathlib import Path

from kaizen_components.message_display import capture, exception, text
from ...orchestration.workspace_path_authority import WorkspacePathAuthority, WorkspacePathError
from ...paths import ENGINE_ROOT, shown_error, stored_path
from . import frames, history as optional_history, retained_history, store
from .relationship_contract import VERSION, validate_payload
from .assemble import assemble, revision_accounting
from .inputs import GitProcessFailed, GitUnavailable, ancestry_order, commit_count, commit_list, commit_revision, git, worktree_revision
from .project import denial, error_capture, error_text, identify, named, retain_identity, shown
from .publish import PublicationFailed, STEPS, publish
from .revision import Revision
from .page import verify_page
from .typescript import TYPESCRIPT_DIR as COMPILER_DIR, TypeScriptBridge, compiler_status

LOCK_NAME = "build.lock"
CANDIDATE_NAME = "knowledge.db.candidate"
PAGE_CANDIDATE_NAME = "knowledge_graph.html.candidate"
TYPESCRIPT_DIR = "typescript"
ERROR_TEXT = 300
NODE_SECONDS = 60


def select_commits(root, mode, window, store_path):
    """The commits to extract, oldest first, and the history facts: the window, what the repository holds beyond it,
    and what a reconcile kept from the store. An unreadable retained object preserves stored history through the unavailable fallback.
    The window's commits and the ones a reconcile
    keeps take one ancestry order, git rev-list --topo-order over all of them, so a commit follows its parents and a
    merge follows both of its parents whatever the committer times say, which stay metadata. HEAD then moves last, so
    it is the newest commit and its time the head time: a kept commit off HEAD's history, left by a rewritten or
    abandoned history path, keeps its place in that order before HEAD, and only a kept commit that descends from HEAD,
    left when HEAD moved back to an earlier commit, comes before its parent."""
    available = commit_count(root)
    window_commits = commit_list(root, window)
    in_window = {sha for sha, _, _ in window_commits}
    kept, dropped, older = [], [], []
    if mode == "reconcile" and Path(store_path).is_file():
        conn = store.open_readonly(store_path)
        try:
            stored = [row for row in store.revisions(conn) if row["kind"] == "commit"]
        finally:
            conn.close()
        for row in stored:
            if row["sha"] in in_window:
                continue
            try:
                git(["cat-file", "-e", f"{row['sha']}^{{commit}}"], root)
            except GitProcessFailed:
                raise
            except GitUnavailable as error:
                if not any(message in str(error).lower() for message in ("not a valid object", "bad object", "could not get object info")):
                    raise
                raise GitUnavailable(f"retained commit {row['sha']} is unavailable; stored history is preserved unverified: {shown_error(error)}") from error
            older.append((row["sha"], row["short"], row["time"]))
            kept.append(row["short"])
    held = {entry[0]: entry for entry in older + window_commits}
    order = ancestry_order(root, list(held)) if held else []
    if window_commits:
        order.remove(window_commits[-1][0])
        order.append(window_commits[-1][0])
    commits = [held[sha] for sha in order]
    history = {"mode": mode, "window": window, "available": available, "retained": len(commits), "kept_beyond_window": kept, "dropped": dropped,
               "older_not_indexed": max(available - window, 0), "limit_reached": available > window,
               "oldest": commits[0][1] if commits else None, "newest": commits[-1][1] if commits else None}
    return commits, history


def node_version(node):
    """The version node reports and None, or None and why it reported none: it could not run, exited with an error or no
    version, or did not finish within NODE_SECONDS."""
    try:
        completed = subprocess.run([node, "--version"], capture_output=True, text=True, check=False, timeout=NODE_SECONDS)
    except subprocess.TimeoutExpired:
        return None, f"{node} --version did not finish within {NODE_SECONDS} seconds"
    except OSError as error:
        return None, f"{node} --version could not run: {error_text(error)}"
    version = completed.stdout.strip()
    if completed.returncode != 0 or not version:
        return None, f"{node} --version exited {completed.returncode} without a version"
    return version, None


class Phases:
    """Seconds per build phase, each closed in order: inputs, extraction, candidates, publication."""

    def __init__(self):
        self.seconds = {}
        self.last = time.monotonic()

    def close(self, name):
        now = time.monotonic()
        self.seconds[name] = round(now - self.last, 2)
        self.last = now


def extract(root, commits, bridge, exclude=(), typescript_gap=None, source_policy=None, stored=None, key=None):
    """Extract source revisions and their accounting; skipped paths never become subjects. A commit whose frame in
    ``stored`` carries ``key`` is read from it in place of being extracted. The graphs, their accounting, the working
    tree's identity, each commit's frame as its sha, key, accounting row and frame, and the short shas read from frames
    and extracted."""
    graphs, accounting, written, origins = [], [], [], {"reused": [], "extracted": []}
    for sha, short, stamp in commits:
        found = (stored or {}).get(sha)
        if found is not None and found[0] == key:
            row, frame = found[1], found[2]
            graph = frames.decode(frame)
            if bridge is not None and bridge.version is None:
                bridge.version = row["typescript"]["version"]
            origins["reused"].append(short)
        else:
            paths, blobs, identity, gaps = commit_revision(root, sha, short, stamp, exclude)
            graph = Revision(paths, blobs, typescript=bridge, gaps=gaps).extract()
            row = revision_accounting(graph, identity, len(graphs) + 1, f"commit {short}", bridge, typescript_gap)
            frame = frames.encode(graph)
            origins["extracted"].append(short)
        graphs.append(graph)
        accounting.append({**row, "rev": len(graphs), "label": f"commit {short}"})
        written.append((sha, key, accounting[-1], frame))
    try:
        paths, blobs, identity, gaps = worktree_revision(root, exclude, source_policy)
    except OSError as error:
        raise denial("DENIED_GRAPH_SOURCE_UNAVAILABLE", {
            "project": shown(root.resolve()), "reason": error_capture(error),
            "required_action": text('runtime.manage.graph.build.source')},
                           exit_code=2) from error
    if not identity["collection"]["consistent"]:
        raise denial("DENIED_GRAPH_SOURCE_UNSTABLE", {
            "project": shown(root.resolve()), "collection": identity["collection"],
            "required_action": text('runtime.manage.graph.build.unstable')}, exit_code=2)
    graph = Revision(paths, blobs, typescript=bridge, gaps=gaps).extract()
    graphs.append(graph)
    accounting.append(revision_accounting(graph, identity, len(graphs), "working tree", bridge, typescript_gap))
    return graphs, accounting, identity, written, origins


def acquire_lock(staging):
    """The build lock in the staging directory, held for this process, with its path authority; a lock another build
    holds denies, naming the staging directory as a denial names one, so an external project's staging on another
    volume is shown under the declared root that holds it rather than by its bare name."""
    authority = WorkspacePathAuthority(staging)
    try:
        return authority, authority.acquire_process_lock(LOCK_NAME)
    except (WorkspacePathError, OSError) as error:
        authority.close()
        raise denial("DENIED_GRAPH_BUILD_RUNNING", {"staging": named(staging), "reason": error_capture(error),
                           "required_action": text('runtime.manage.graph.build.lock')}, exit_code=2) from error


def release_lock(authority, lock):
    """Release the build lock; the failures as text, never raised."""
    failures = []
    for closer in (lock.close, authority.close):
        try:
            closer()
        except Exception as error:
            failures.append(f"the build lock was not released: {error_text(error)}")
    return failures


def clean_staging(staging, bridge_dir):
    """Remove the candidate files and the TypeScript bridge directory a build made; what the directory still holds
    beside the lock file and the failures, which are returned and never raised."""
    failures = []
    for name in (CANDIDATE_NAME, PAGE_CANDIDATE_NAME):
        path = staging / name
        try:
            if path.exists():
                path.unlink()
        except OSError as error:
            failures.append(f"{name} was not removed: {error_text(error)}")
    try:
        if bridge_dir.is_dir():
            shutil.rmtree(bridge_dir)
    except OSError as error:
        failures.append(f"{bridge_dir.name} was not removed: {error_text(error)}")
    try:
        remaining = sorted(entry.name for entry in staging.iterdir() if entry.name != LOCK_NAME)
    except OSError as error:
        remaining, failures = None, [*failures, f"the staging directory was not listed: {error_text(error)}"]
    return remaining, failures


def run(root, mode, settings, store_path, page_path, staging, register=None, render=None, node="node", exclude=(), project=None,
        read_back=None):
    """One rebuild or reconcile over the repository at the root into the store and page paths, staged under the staging
    directory; ``register`` receives the registration JSON text and ``read_back`` returns the stored registration text,
    ``render`` writes the page from the payload, each ``exclude`` path and everything beneath it are left out of every
    revision, recorded in the snapshot and honoured by freshness reads, and ``project`` is the checkout identity the
    payload and registration carry, identified from the root when not given."""
    started = time.monotonic()
    root, store_path, page_path, staging, exclude = Path(root), Path(store_path), Path(page_path), Path(staging), frozenset(exclude)
    staging.mkdir(parents=True, exist_ok=True)
    store_path.parent.mkdir(parents=True, exist_ok=True)
    authority, lock = acquire_lock(staging)
    bridge_dir = staging / TYPESCRIPT_DIR
    report = failed = None
    try:
        phases = Phases()
        checkout = project if project is not None else identify(root)
        retained = retained_history.load(store_path)
        stored = store.stored_frames(store_path)
        if retained is not None:
            if retained[0]["project"]["checkout_id"] != checkout["checkout_id"]:
                raise denial("DENIED_GRAPH_PROJECT_MISMATCH", {
                    "store": stored_path(store_path), "reason": text('runtime.manage.graph.build.checkout'),
                    "required_action": text('runtime.manage.graph.build.restore')}, exit_code=2)
            checkout = retain_identity(checkout, retained[0]["project"])
        capability = optional_history.probe(root)
        commits, history = [], None
        if capability["available"]:
            try:
                commits, history = select_commits(root, mode, settings["history_commits"], store_path)
            except GitUnavailable as error:
                capability = optional_history.unavailable(error)
        if history is None:
            history = {"mode": mode, "window": settings["history_commits"], "available": None, "retained": 0,
                       "kept_beyond_window": [], "dropped": [], "older_not_indexed": None, "limit_reached": False,
                       "oldest": None, "newest": None}
        history.update(capability=capability, refreshed=capability["available"])
        compiler, found = compiler_status(ENGINE_ROOT, node), None
        if compiler["available"]:
            found, gap = node_version(node)
            if gap is not None:
                compiler = {**compiler, "available": False, "reason": gap}
        bridge = TypeScriptBridge(root, bridge_dir, node=node) if compiler["available"] else None
        key = frames.frame_key(ENGINE_ROOT / COMPILER_DIR, found, compiler["reason"], exclude)
        phases.close("inputs")
        try:
            graphs, accounting, identity, written, origins = extract(root, commits, bridge, exclude, compiler["reason"], settings.get("source_policy"),
                                                                     stored if mode == "reconcile" else None, key)
        except GitUnavailable as error:
            capability = optional_history.unavailable(error)
            commits = []
            history.update(capability=capability, refreshed=False, available=None, retained=0, dropped=[])
            graphs, accounting, identity, written, origins = extract(root, [], bridge, exclude, compiler["reason"], settings.get("source_policy"))
        phases.close("extraction")
        versions = {"typescript": bridge.version if bridge else None, "node": found if bridge else None, "typescript_gap": compiler["reason"]}
        data = assemble(graphs, accounting, checkout, identity, versions, history, commits[-1][2] if commits else None, exclude)
        if not capability["available"]:
            data, accounting = retained_history.merge(retained, data, accounting)
            # The stored commits stay as they were, so their frames are carried over for the next reconcile with Git.
            written = [(sha, *value) for sha, value in stored.items()]
        candidate = staging / CANDIDATE_NAME
        store.write_candidate(candidate, data, accounting, written)
        conn = store.open_readonly(candidate)
        try:
            reloaded = store.load_payload(conn)
            table_counts = store.counts(conn)
        finally:
            conn.close()
        if reloaded != data:
            raise exception(RuntimeError, 'runtime.manage.graph.build.reload')
        page_candidate = None
        if render is not None:
            page_candidate = staging / PAGE_CANDIDATE_NAME
            # The page embeds the payload as the store gives it back, so a page rendered again from the store later is
            # the same bytes while the view files are unchanged.
            try:
                render(reloaded, page_candidate)
            except Exception as error:
                raise PublicationFailed(STEPS[0], error, "no live artifact was touched") from error
            try:
                verify_page(page_candidate, reloaded)
            except Exception as error:
                raise PublicationFailed(STEPS[1], error, "no live artifact was touched") from error
        phases.close("candidates")
        registration = {"store_path": stored_path(store_path), "page_path": stored_path(page_path) if render is not None else None,
                        "project": checkout, "built": data["built"], "head": identity["head"], "dirty": identity["dirty"], "input_sha256": identity["input_sha256"],
                        "revisions": len(accounting), "relationship_version": VERSION}
        try:
            publication = publish(candidate, page_candidate, store_path, page_path, register, registration, read_back)
        except store.StoreBusy as error:
            raise denial("DENIED_GRAPH_STORE_BUSY", {"store": stored_path(store_path), "reason": capture(error, conversion="s"),
                               "required_action": text('runtime.manage.graph.build.busy')}, exit_code=2) from error
        phases.close("publication")
        report = {"status": "OK", "mode": mode, "project": checkout, "store": {"path": registration["store_path"], **publication["store"], "tables": table_counts},
                  "page": publication["page"], "registered": register is not None, "phases": phases.seconds,
                  "snapshot": {key: data["snapshot"][key] for key in ("head", "head_time", "built", "dirty", "status_rows", "status_sha256", "input_sha256", "subjects",
                                                                        "collection", "excluded", "source_policy", "input_version", "source_sha256", "relationship_version")},
                  "history": history, "revisions": [{"rev": row["rev"], "label": row["label"], "files": row["files"], "parsed": row["parsed"], "skipped": row["skipped"],
                                                     "failures": row["failures"], "typescript": row["typescript"], "calls": row["calls"]} for row in data["revisions"]],
                  "stats": data["stats"], "frames": origins, "typescript": compiler, "retained_tests": publication["retained"], "extractor": data["snapshot"]["extractor"],
                  "failures_after_publication": publication["failures"], "seconds": round(time.monotonic() - started, 1)}
    except PublicationFailed as error:
        failed = error
        raise
    finally:
        remaining, cleanup = clean_staging(staging, bridge_dir)
        cleanup.extend(release_lock(authority, lock))
        if report is not None:
            report["staging_remaining"] = remaining
            report["failures_after_publication"].extend({"step": "staging cleanup", "reason": reason, "outcome": "the publication is complete"} for reason in cleanup)
        elif failed is not None and cleanup:
            failed.outcome = f"{failed.outcome}; staging cleanup: {'; '.join(cleanup)}"
    return report


def restore_page(store_path, page_path, staging, current, register, read_back, render):
    """Render the page again from the store and publish it alone under the build lock. ``current``, called once the
    lock is held, answers the registration and the payload to render, or None when the page no longer needs restoring,
    and denies when the store no longer matches its registration; the page is rendered and verified in staging and
    published with the registration read back, the store left as it is (publish.py). The publication facts with the
    staging entries left and the failures after publication, or None when nothing was published."""
    staging, page_path = Path(staging), Path(page_path)
    staging.mkdir(parents=True, exist_ok=True)
    authority, lock = acquire_lock(staging)
    publication = failed = None
    try:
        found = current()
        if found is not None:
            registration, data = found
            validate_payload(data)
            candidate = staging / PAGE_CANDIDATE_NAME
            try:
                render(data, candidate)
            except Exception as error:
                raise PublicationFailed(STEPS[0], error, "no live artifact was touched") from error
            try:
                verify_page(candidate, data)
            except Exception as error:
                raise PublicationFailed(STEPS[1], error, "no live artifact was touched") from error
            publication = publish(None, candidate, store_path, page_path, register, {**registration, "page_path": stored_path(page_path)}, read_back)
    except PublicationFailed as error:
        failed = error
        raise
    finally:
        remaining, cleanup = clean_staging(staging, staging / TYPESCRIPT_DIR)
        cleanup.extend(release_lock(authority, lock))
        if publication is not None:
            publication["staging_remaining"] = remaining
            publication["failures"].extend({"step": "staging cleanup", "reason": reason, "outcome": "the publication is complete"} for reason in cleanup)
        elif failed is not None and cleanup:
            failed.outcome = f"{failed.outcome}; staging cleanup: {'; '.join(cleanup)}"
    return publication
