"""Deploy tasks: the file outcomes that make one target root hold an accepted candidate exactly.

The plan compares the staged candidate with a named target root, read the way the inventory reads a source root
(version-control folders and a subject marker left out, linked paths and special files refused). A candidate file the
target lacks is created, one whose bytes differ is edited, and a target file the candidate does not hold is retired,
since the campaign's source copy keeps it. Each task names the live hash it expects to find and the hash it leaves,
None where the file is absent. Writes come before retirements, each group in path order, so a file a new reference
links exists before an old one goes. A target path that differs from a candidate path only by letter case refuses,
since on a case-insensitive file system the write and the retirement would meet in one file.

The sealed plan binds the candidate and the review that accepted it. When the owner approves, ``insert`` makes its
tasks the campaign's ``deploy`` tasks, one per file, inside the approval's transaction: the subject is the target path,
the input hash the live hash, and the detail the action and the expected hash.
"""

from .contracts import checked, require, seal, sha
from .inventory import walk
from .paths import no_links, stored, within
from .review import accepted

ACTIONS = ("create", "edit", "retire")


def plan(candidate, verification, review, target):
    """The sealed deploy plan of an accepted candidate for one target root, which need not exist yet."""

    checked(candidate, "candidate")
    accepted(verification, review)
    require(verification["candidate_digest"] == candidate["digest"], "stale", "The review accepts another candidate")
    root = no_links(target)
    require(not root.exists() or root.is_dir(), "target", f"{stored(root)} is no folder")
    present = walk(root)[0] if root.exists() else []
    live = {path: sha(within(root, path).read_bytes()) for path in present}
    expected = {record["path"]: record["sha256"] for record in candidate["outputs"]}
    folded = {path.casefold(): path for path in present}
    clashes = sorted(f"{folded[path.casefold()]} and {path}" for path in expected
                     if path not in live and path.casefold() in folded)
    require(not clashes, "target_case", f"paths differ only by letter case: {'; '.join(clashes)}")
    tasks = [{"path": path, "action": "edit" if path in live else "create", "live": live.get(path), "expected": digest}
             for path, digest in sorted(expected.items()) if live.get(path) != digest]
    tasks += [{"path": path, "action": "retire", "live": live[path], "expected": None}
              for path in sorted(set(live) - set(expected))]
    return seal("deploy_plan", candidate_digest=candidate["digest"], review_digest=review["digest"],
                target=stored(root), tasks=tasks)


def insert(connection, campaign_id, deploy_plan):
    """Make the approved plan current under stable task IDs inside the approval transaction."""

    from ..database import tasks
    from ..database.connection import encode

    checked(deploy_plan, "deploy_plan")
    active = connection.execute("SELECT count(*) FROM tasks WHERE campaign_id = ? AND kind = 'deploy' "
                                "AND state = 'claimed'", (campaign_id,)).fetchone()[0]
    require(not active, "work_active", "Finish claimed deployment work before replacing its plan")
    connection.execute("UPDATE tasks SET state = 'skipped', detail = ?, result = NULL, finished_at = NULL "
                       "WHERE campaign_id = ? AND kind = 'deploy'", (encode({"inactive": True}), campaign_id))
    for position, item in enumerate(deploy_plan["tasks"]):
        detail = {"action": item["action"], "expected": item["expected"]}
        updated = connection.execute(
            "UPDATE tasks SET state = 'ready', position = ?, input_sha256 = ?, detail = ?, verdicts = 0, "
            "claimed_at = NULL, holder = NULL, lease_expires = NULL WHERE campaign_id = ? AND kind = 'deploy' "
            "AND shard = 0 AND subject = ?",
            (position, item["live"], encode(detail), campaign_id, item["path"]),
        ).rowcount
        if not updated:
            tasks.insert(connection, campaign_id, "deploy", [(0, item["path"], position, item["live"])],
                         details=[detail])
    return len(deploy_plan["tasks"])


def active(campaign_id, *, path=None, states=None):
    """Current deployment rows; only rows explicitly deactivated by plan replacement are excluded."""

    from ..database import tasks
    rows = tasks.listing(campaign_id, kinds=("deploy",), states=states, path=path)
    return [row for row in rows if not isinstance(row.detail, dict) or not row.detail.get("inactive")]
