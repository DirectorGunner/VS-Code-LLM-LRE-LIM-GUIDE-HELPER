"""Advisory exact authored copies and definition namespace collisions."""

import json

from .item_comparison import compare_bodies


def overlap_findings(conn, record: dict, *, min_percent=90, min_words=12, published_only=False) -> list[dict]:
    head = "e.published_revision_id" if published_only else "COALESCE(e.draft_revision_id,e.published_revision_id)"
    rows = conn.execute(
        "SELECT e.id,e.kind,r.id,r.body,r.term,r.metadata_json,r.placement_json "
        f"FROM doctrine_entity e JOIN doctrine_revision r ON r.id={head} "
        "WHERE e.namespace_id=? AND e.audience=? AND e.id!=? ORDER BY e.id",
        (record["namespace_id"], record["audience"], record["entity_id"]))
    findings = []
    for identity, kind, revision, body, term, meta, placement in rows:
        metadata = json.loads(meta)
        kinds = []
        if record["body"] == body:
            kinds.append("exact_body")
        if record["kind"] == kind == "definition":
            if record["term"].strip().casefold() == term.strip().casefold():
                kinds.append("definition_term")
            if record["metadata"].get("semantic_key") == metadata.get("semantic_key"):
                kinds.append("definition_key")
        comparison = compare_bodies(record["body"], body, min_percent=min_percent, min_words=min_words)
        if comparison["matches"] and "exact_body" not in kinds:
            kinds.append("near_copy")
        if kinds or comparison["truncated"]:
            findings.append({"advisory": True, "kinds": kinds, "entity_id": identity, "revision_id": revision,
                             "placement": json.loads(placement), "body": body, "term": term,
                             "metadata": metadata, "comparison": comparison})
    return findings
