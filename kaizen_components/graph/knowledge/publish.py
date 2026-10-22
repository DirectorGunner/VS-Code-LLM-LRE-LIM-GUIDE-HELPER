"""Publication of one build. Every candidate fact is settled before the first live change: the candidate store is
prepared (retained test rows carried over, integrity checked), both candidates are hashed and measured, the registration
text is completed with both digests, the earlier registration is read back, and the earlier store and page are copied
into a new directory under the store's recovery directory with their digests. A failure up to there, or a refused store
rename, changes nothing live and removes the copies made so far, naming any it could not remove. The live steps then run
in order, each checked: the store rename and the live store's digest, the page rename and the live page's digest, and
the registration. A failure after the first live change puts each changed artifact back from its copy and checks the
restored digest, or removes it when no earlier one existed. A copy that cannot be put back stays in the recovery
directory, and the failure says the state is inconsistent and names the copy; no later step deletes it. A registration
call that raises is followed by a read-back: the new registration in place means the publication is complete and the
error is reported beside it, the earlier one means the artifacts are put back, and anything else, or a read-back that
fails, puts them back and reports the registration as unknown. The recovery copies are removed only after a verified
success or once every copy was moved back, and a removal that fails is reported without changing the outcome. A page
rendered again from a verified store publishes alone: with no candidate store, the store and its registered digest stay
as they are, and only the page and the registration change, through the same copies, checks and put-backs. Nothing here
is crash-safe or guarded against concurrent readers: a process stopped between steps leaves the state its last completed
step made, with the copies still in the recovery directory, and a reader holding a file open can make a rename fail,
which is handled like any other failed step."""
import os
import shutil
from datetime import datetime, timezone
from pathlib import Path

from kaizen_components.json_text import json_text
from ...hashing import file_sha256
from . import store
from .project import error_capture, error_text, shown
from kaizen_components.message_display import attach, capture, exception, text as owned_text

RECOVERY_DIR = "recovery"
STEPS = ("page rendering", "page verification", "preparation", "live store check", "page replacement", "live page check", "registration")
UNTOUCHED = "no live artifact was touched"


class PublicationFailed(RuntimeError):
    """A publication step failed: the step, the error, what the live artifacts are now, whether store, page and
    registration still describe one build, and the recovery copies left for inspection."""

    def __init__(self, step, error, outcome, consistent=True, recovery=()):
        self.step, self.error, self.outcome, self.consistent, self.recovery = step, error, outcome, consistent, list(recovery)
        super().__init__(f"{step} failed: {error_text(error)}; {outcome}")


class Recovery:
    """Copies of the live artifacts in one new directory under the recovery root, each with the digest it was written with."""

    def __init__(self, root):
        self.root, self.path = Path(root), None

    def keep(self, live):
        live = Path(live)
        if not live.is_file():
            return None
        if self.path is None:
            self.path = new_directory(self.root)
        copy = self.path / live.name
        shutil.copyfile(live, copy)
        return {"path": copy, "sha256": file_sha256(copy)}

    def remove(self, *, owned=False):
        """Remove the copies and the directory; the failures as text, never raised."""
        if self.path is None or not self.path.exists():
            return []
        failures = []
        for entry in sorted(self.path.iterdir()):
            try:
                entry.unlink()
            except OSError as error:
                message = owned_text('runtime.manage.graph.publish.copy_cleanup', path=capture(shown(entry)), reason=error_capture(error))
                failures.append(message if owned else message.canonical)
        if not failures:
            try:
                self.path.rmdir()
                if not any(self.root.iterdir()):
                    self.root.rmdir()
            except OSError as error:
                message = owned_text('runtime.manage.graph.publish.directory_cleanup', path=capture(shown(self.path)), reason=error_capture(error))
                failures.append(message if owned else message.canonical)
        return failures


def new_directory(root):
    """A directory under the root named by the current UTC time, never one that existed before."""
    root.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    for number in range(1000):
        candidate = root / (stamp if number == 0 else f"{stamp}-{number}")
        try:
            candidate.mkdir()
            return candidate
        except FileExistsError:
            continue
    raise exception(FileExistsError, 'runtime.manage.graph.publish.recovery', root=capture(shown(root)))


def checked(live, expected, label):
    """Raise when the live file's digest is not the expected one."""
    if file_sha256(live) != expected:
        raise exception(ValueError, 'runtime.manage.graph.publish.digest', label=capture(label))


def put_back(live, copy):
    """Restore the live file from its copy and check the digest, or remove it when no earlier one existed: the outcome
    text and whether the earlier state holds."""
    live = Path(live)
    if copy is None:
        try:
            if live.exists():
                live.unlink()
                return "removed, as no earlier one existed", True
            return "absent, as before", True
        except OSError as error:
            return f"left in place, as its removal failed: {error_text(error)}", False
    try:
        os.replace(copy["path"], live)
    except OSError as error:
        return f"not restored: {error_text(error)}; its earlier copy stays at {shown(copy['path'])}", False
    try:
        checked(live, copy["sha256"], live.name)
    except (OSError, ValueError) as error:
        return f"restored, but its check failed: {error_text(error)}", False
    return "restored and checked", True


def registration_state(read_back, text, earlier):
    """What the stored registration is after a failed register call: new, earlier or unknown, with the reason for unknown."""
    if read_back is None:
        return "unknown", "no read-back was given"
    try:
        now = read_back()
    except Exception as error:
        return "unknown", f"the read-back failed: {error_text(error)}"
    if now == text:
        return "new", None
    if now == earlier:
        return "earlier", None
    return "unknown", "the stored registration is neither the earlier one nor the new one"


def rolled_back(step, error, changed, copies, recovery, registration="the registration was not written", registration_held=True):
    """Put every changed artifact back, newest change first, drop the copies of artifacts that never changed, and the
    failure that says what holds now; the copies that could not be put back stay and are named."""
    parts, consistent = [], registration_held
    for label, live in reversed(changed):
        outcome, held = put_back(live, copies[label])
        parts.append(f"the {label} is {outcome}")
        consistent = consistent and held
    for label, copy in copies.items():
        if copy is not None and label not in dict(changed) and copy["path"].exists():
            try:
                copy["path"].unlink()
            except OSError as failure:
                parts.append(f"the unused copy {shown(copy['path'])} was not removed: {error_text(failure)}")
    left = [shown(entry) for entry in sorted(recovery.path.iterdir())] if recovery.path is not None and recovery.path.exists() else []
    if not left:
        parts.extend(recovery.remove())
    parts.append(registration)
    return PublicationFailed(step, error, "; ".join(parts), consistent, left)


def prepare(candidate, page_candidate, store_path, page_path, registration, read_back):
    """Every fact the live steps need, computed with nothing live changed: the retained test-row fingerprint, the
    candidates' sizes and digests, the registration text, the earlier registration and the recovery copies; with no
    candidate store, the store and its registered digest stay as they are. A failure removes the copies made so far and
    names any it could not remove."""
    retained = store.prepare(candidate, store_path) if candidate is not None else None
    if candidate is not None:
        registration["store_sha256"] = file_sha256(candidate)
    registration["page_sha256"] = file_sha256(page_candidate) if page_candidate is not None else None
    facts = {"store": None if candidate is None else {"bytes": candidate.stat().st_size, "sha256": registration["store_sha256"]}, "page": None}
    if page_candidate is not None:
        facts["page"] = {"path": registration["page_path"], "bytes": Path(page_candidate).stat().st_size, "sha256": registration["page_sha256"]}
    text = json_text(registration, sort_keys=True)
    earlier = read_back() if read_back is not None else None
    store_path.parent.mkdir(parents=True, exist_ok=True)
    recovery = Recovery(store_path.parent / RECOVERY_DIR)
    try:
        copies = {"store": recovery.keep(store_path) if candidate is not None else None, "page": recovery.keep(page_path) if page_candidate is not None else None}
    except Exception as error:
        raise PublicationFailed(STEPS[2], error, "; ".join([UNTOUCHED, *recovery.remove()])) from error
    return retained, facts, text, earlier, recovery, copies


def publish(candidate, page_candidate, store_path, page_path, register, registration, read_back=None):
    """Publish the candidate store and page and register them, or with no candidate store the page alone; a registration
    already holding the text, as after a page rendered again to the same bytes, is not written again. The retained
    test-row fingerprint, the store and page facts and the failures that followed a completed publication. StoreBusy
    from the store rename propagates with nothing changed; every other failure is a PublicationFailed that says what
    holds."""
    candidate, store_path, page_path = None if candidate is None else Path(candidate), Path(store_path), Path(page_path)
    try:
        retained, facts, text, earlier, recovery, copies = prepare(candidate, page_candidate, store_path, page_path, registration, read_back)
    except PublicationFailed:
        raise
    except Exception as error:
        raise PublicationFailed(STEPS[2], error, UNTOUCHED) from error
    changed = []
    if candidate is not None:
        try:
            os.replace(candidate, store_path)
        except OSError as error:
            message = error_capture(error)
            for note in recovery.remove(owned=True):
                message = capture(owned_text('runtime.manage.graph.publish.join', left=message, right=capture(note)))
            busy = store.StoreBusy(message.canonical)
            if message.message is not None:
                attach(busy, message.message)
            raise busy from error
        changed.append(("store", store_path))
        try:
            checked(store_path, registration["store_sha256"], owned_text('runtime.manage.graph.publish.label_store'))
        except Exception as error:
            raise rolled_back(STEPS[3], error, changed, copies, recovery) from error
    if page_candidate is not None:
        try:
            page_path.parent.mkdir(parents=True, exist_ok=True)
            os.replace(page_candidate, page_path)
        except Exception as error:
            raise rolled_back(STEPS[4], error, changed, copies, recovery) from error
        changed.append(("page", page_path))
        try:
            checked(page_path, registration["page_sha256"], owned_text('runtime.manage.graph.publish.label_page'))
        except Exception as error:
            raise rolled_back(STEPS[5], error, changed, copies, recovery) from error
    failures = []
    if register is not None and text != earlier:
        try:
            register(text)
        except Exception as error:
            state, reason = registration_state(read_back, text, earlier)
            if state == "earlier":
                note = "the earlier registration is in place" if earlier is not None else "no registration exists, as before"
                raise rolled_back(STEPS[6], error, changed, copies, recovery, note) from error
            if state == "unknown":
                raise rolled_back(STEPS[6], error, changed, copies, recovery, f"the registration's state is unknown: {reason}", False) from error
            failures.append({"step": STEPS[6], "reason": error_text(error), "outcome": "the new registration was written before the call raised"})
    failures.extend({"step": "recovery cleanup", "reason": reason, "outcome": "the publication is complete"} for reason in recovery.remove())
    return {"retained": retained, **facts, "failures": failures}
