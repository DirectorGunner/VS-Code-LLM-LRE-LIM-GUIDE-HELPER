#!/usr/bin/env python
"""Seed a private model-candidate research manifest into source_locks through `scope source assess`.

Idempotent: skips candidates whose exact source_id already exists (checked with `scope source search`). Use
--dry-run to print planned actions without writing; it still performs the read-only existence searches. Each
assessment reaches the CLI as a request file in its own work/ allocation, removed when the run ends. The kaizen.py
subprocesses select their project from the folder they start in, the engine root. The default manifest is the
ignored user/files/model-candidates.json; --manifest supports explicit scratch fixtures."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

# Bootstrap only: put the repository on sys.path so the root authority imports.
# Roots come from kaizen_components.paths, never from this file's depth.
_BOOTSTRAP = Path(__file__).resolve().parents[2]
if str(_BOOTSTRAP) not in sys.path:
    sys.path.insert(0, str(_BOOTSTRAP))

from kaizen_components.paths import ENGINE_ROOT, TOOL_ROOT, WORK_ROOT  # noqa: E402
from kaizen_components.workspace_allocation import allocate_work_directory  # noqa: E402

DEFAULT_MANIFEST = TOOL_ROOT / "user" / "files" / "model-candidates.json"
KAIZEN = ENGINE_ROOT / "kaizen.py"


def _kaizen(*args: str) -> tuple[int, dict]:
    """Run a JSON Kaizen command and return its code plus parsed payload or raw-output wrapper."""
    proc = subprocess.run(
        [sys.executable, str(KAIZEN), *args, "--output_json"],
        capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=str(ENGINE_ROOT),
    )
    raw = proc.stdout.strip() or proc.stderr.strip()
    try:
        payload = json.loads(raw) if raw else {}
    except json.JSONDecodeError:
        payload = {"_raw": raw}
    return proc.returncode, payload


def _exists(source_id: str) -> bool:
    """Return whether the source store holds an exact source ID; fail closed when the search fails."""
    rc, payload = _kaizen("scope", "source", "search", "--query", source_id, "--limit", "1000000")
    if rc != 0 or payload.get("status") != "OK":
        detail = payload.get("code") or payload.get("_raw") or payload
        raise RuntimeError(f"source search failed: {detail}")
    return any(r.get("source_id") == source_id for r in payload.get("records", []))


def main(argv: list[str] | None = None) -> int:
    """Seed missing candidates through `scope source assess`, honoring dry-run; return 1 on failure or 2 on bad input."""
    parser = argparse.ArgumentParser(description="Seed the model-candidate registry into source_locks.")
    parser.add_argument("--dry-run", action="store_true", help="print planned actions without writing")
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST, help="private research manifest")
    args = parser.parse_args(argv)

    try:
        data = json.loads(args.manifest.read_text(encoding="utf-8"))
        candidates = data["candidates"]
        if not isinstance(candidates, list):
            raise TypeError("'candidates' must be a list")
    except (OSError, json.JSONDecodeError, KeyError, TypeError) as exc:
        print(f"manifest error: {args.manifest}: {exc}", file=sys.stderr)
        return 2
    created = skipped = failed = 0
    work = None
    if not args.dry_run:
        work = allocate_work_directory(WORK_ROOT, "model_candidate_seed_requests")
    request = work.path / "assess.json" if work is not None else None
    try:
        for cand in candidates:
            sid = cand["source_id"]
            try:
                exists = _exists(sid)
            except RuntimeError as exc:
                print(f"FAILED: {sid}: {exc}", file=sys.stderr)
                failed += 1
                continue
            if exists:
                print(f"skip (exists): {sid}")
                skipped += 1
                continue
            summary = f"{cand['role']}. Disposition: {cand['disposition']}."
            if request is None:
                print(f"would add: {sid} [{cand['authority_tier']}] {cand['license']} -> {cand['url']}")
                continue
            request.write_text(json.dumps({
                "source_id": sid, "authority_tier": cand["authority_tier"], "url_or_repository": cand["url"],
                "version_or_commit": cand["version_or_commit"], "license": cand["license"],
                "summary": summary, "body": cand["notes"],
            }), encoding="utf-8", newline="\n")
            rc, payload = _kaizen("scope", "source", "assess", "--input_json", str(request))
            if rc == 0 and payload.get("status") == "OK":
                print(f"added: {sid} ({payload.get('id')})")
                created += 1
            else:
                detail = payload.get("code") or payload.get("_raw") or payload
                print(f"FAILED: {sid}: {detail}", file=sys.stderr)
                failed += 1
    finally:
        if work is not None:
            request.unlink(missing_ok=True)
            work.path.rmdir()
    print(f"\nseeded={created} skipped={skipped} failed={failed} (total={len(candidates)})")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
