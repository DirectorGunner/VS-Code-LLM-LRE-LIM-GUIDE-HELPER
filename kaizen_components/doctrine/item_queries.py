"""Literal bounded search and exact revision return over explicit publication states."""

from kaizen_components.language_text import flag, word

import json
from typing import NoReturn

from ..db import read_retry
from ..denials import KaizenDenied
from .application_selection import published_document
from .item_metadata import in_force
from .item_store import read_revision
from .item_overlap import overlap_findings

TEXT = {
    "query": "supply one nonblank keyword or literal phrase, valid noun/state and a limit from 1 through 100",
    "selector": "select an exact entity/revision or qualify the display ID with its document and state",
    "ambiguous": "use the permanent entity ID or exact revision ID from the candidates",
    "missing": "search the requested publication state for an existing item",
    "document": "name a published document of this noun, namespace and scope with --document_id alone",
}

_OWNED_TEXT = TEXT
_DEFAULT_TEXT = TEXT.copy()


def _text(reason):
    value = TEXT[reason]
    if TEXT is not _OWNED_TEXT or reason not in _DEFAULT_TEXT or value != _DEFAULT_TEXT[reason]:
        return value
    if reason == 'query':
        return word('runtime.manage.doctrine_authoring.item_queries.query')
    if reason == 'selector':
        return word('runtime.manage.doctrine_authoring.item_queries.selector')
    if reason == 'ambiguous':
        return word('runtime.manage.doctrine_authoring.item_queries.ambiguous')
    if reason == 'missing':
        return word('runtime.manage.doctrine_authoring.item_queries.missing')
    if reason == 'document':
        return word('runtime.manage.doctrine_authoring.item_queries.document', flag_document=flag('--document_id'))
# rules owns rule documents and HTML design references; definitions owns definition documents.
DOCUMENT_KINDS = {"rule": ("rules", "design-reference"), "definition": ("definitions",)}
STATES = {"published": "r.id=e.published_revision_id", "draft": "r.id=e.draft_revision_id", "history": "1=1"}


def _deny(reason: str, **details) -> NoReturn:
    raise KaizenDenied("DENIED_RULE_QUERY_" + reason.upper(),
                       {**details, "required_action": _text(reason)}, exit_code=2)


def revision_candidates(conn, *, namespace_id, kind, scope, state):
    if not isinstance(state, str) or state not in STATES or kind not in ("rule", "definition") or scope not in ("project", "machine"):
        _deny("query")
    rows = conn.execute("SELECT r.id,e.id,r.placement_json,r.body,r.term,r.revision_number,r.metadata_json "
                        "FROM doctrine_revision r JOIN doctrine_entity e ON e.id=r.entity_id "
                        f"WHERE e.namespace_id=? AND e.kind=? AND e.audience=? AND {STATES[state]} "
                        "ORDER BY e.id,r.revision_number DESC", (namespace_id, kind, scope))
    for revision_id, entity_id, placement, body, term, number, metadata in rows:
        placed = json.loads(placement)
        path = conn.execute("SELECT r.path FROM doctrine_document_revision r JOIN doctrine_membership m "
                            "ON m.document_revision_id=r.id WHERE m.item_revision_id=? ORDER BY r.revision_number DESC LIMIT 1",
                            (revision_id,)).fetchone()
        if path is None:
            path = conn.execute("SELECT r.path FROM doctrine_document d JOIN doctrine_document_revision r "
                                "ON r.id=d.published_revision_id WHERE d.id=?", (placed["document_id"],)).fetchone()
        yield {"revision_id": revision_id, "entity_id": entity_id, "placement": placed,
               "body": body, "term": term, "revision_number": number, "metadata": json.loads(metadata),
               "path": path[0] if path else None}


def _selected(item, identifier, document_id):
    return (identifier is None or identifier in (item["entity_id"], item["revision_id"], item["placement"]["display_id"])) \
        and (document_id is None or item["placement"]["document_id"] == document_id)


def _snippet(value: str, phrase: str, sensitive: bool) -> str:
    text, query = (value, phrase) if sensitive else (value.casefold(), phrase.casefold())
    index = text.find(query)
    if not sensitive and index >= 0:
        # Case folding can expand a Unicode character; map the location back to authored text.
        folded_length = 0
        for position, character in enumerate(value):
            folded_length += len(character.casefold())
            if folded_length > index:
                index = position
                break
    start = max(0, index - 60)
    end = min(len(value), start + 240)
    return ("…" if start else "") + value[start:end] + ("…" if end < len(value) else "")


def search_items(*, namespace_id: str, kind: str, scope="project", query=None, identifier=None,
                 document_id=None, state="published", case_sensitive=False, limit=20, similar_to=None,
                 min_percent=90, min_words=12, path=None, category=None) -> dict:
    if type(case_sensitive) is not bool or type(limit) is not int or not 1 <= limit <= 100:
        _deny("query")
    if query is not None and (not isinstance(query, str) or not query.strip()):
        _deny("query")
    if any(value is not None and (not isinstance(value, str) or not value.strip())
           for value in (identifier, document_id, similar_to, path, category)):
        _deny("selector")

    def operation(conn):
        matches = []
        comparisons = None
        if similar_to is not None:
            selected = [item for item in revision_candidates(conn, namespace_id=namespace_id, kind=kind, scope=scope, state=state)
                        if _selected(item, similar_to, document_id)]
            if len(selected) != 1:
                _deny("ambiguous" if selected else "missing")
            target = read_revision(conn, selected[0]["revision_id"])
            comparisons = {finding["revision_id"]: finding for finding in overlap_findings(
                conn, target, min_percent=min_percent, min_words=min_words, published_only=state == "published")}
        for item in revision_candidates(conn, namespace_id=namespace_id, kind=kind, scope=scope, state=state):
            if not _selected(item, identifier, document_id):
                continue
            if path is not None and item["path"] != path:
                continue
            categories = item["metadata"].get("categories", [item["metadata"].get("category", "")])
            if category is not None and category.casefold() not in [value.casefold() for value in categories]:
                continue
            if comparisons is not None and item["revision_id"] not in comparisons:
                continue
            searchable = item["term"] + "\n" + item["body"]
            if query is not None:
                haystack, needle = (searchable, query) if case_sensitive else (searchable.casefold(), query.casefold())
                if needle not in haystack:
                    continue
            if len(matches) == limit:
                return {"status": "OK", "matches": matches, "truncated": True}
            matches.append({key: item[key] for key in ("entity_id", "revision_id", "revision_number", "placement")} |
                           {"snippet": _snippet(searchable, query or "", case_sensitive)} |
                           ({"path": item["path"]} if item["path"] else {}))
            if comparisons is not None:
                finding = comparisons[item["revision_id"]]
                matches[-1]["comparison"] = finding["comparison"]
                matches[-1]["advisory"] = True
                matches[-1]["kinds"] = finding["kinds"]
        return {"status": "OK", "matches": matches, "truncated": False}

    return read_retry(operation)


def return_item(*, namespace_id: str, kind: str, identifier: str, scope="project",
                state="published", document_id=None) -> dict:
    if not isinstance(identifier, str) or not identifier.strip():
        _deny("selector")

    def operation(conn):
        candidates = []
        for item in revision_candidates(conn, namespace_id=namespace_id, kind=kind, scope=scope, state=state):
            if _selected(item, identifier, document_id):
                candidates.append({key: item[key] for key in ("entity_id", "revision_id", "placement")})
                if len(candidates) == 2:
                    _deny("ambiguous", candidates=candidates)
        if not candidates:
            _deny("missing")
        record = read_revision(conn, candidates[0]["revision_id"])
        result = {"status": "OK", "revision": record}
        protection = record["metadata"].get("protection")
        if record["audience"] == "machine" and protection and in_force(record["metadata"]):
            from ..orchestration.policy_snapshots.paths_and_snapshots import canonicalize_path

            result["effective_protection"] = {"kind": protection["kind"],
                                               "prefixes": [canonicalize_path(path) for path in protection["prefixes"]]}
        return result

    return read_retry(operation)


def return_document(*, namespace_id: str, kind: str, document_id: str, scope="project", state="published") -> dict:
    """One document's published revision: identity, path, metadata, framing, file hash and ordered members."""
    if not isinstance(document_id, str) or not document_id.strip() or state != "published":
        _deny("document")

    def operation(conn):
        document = published_document(conn, document_id)
        if document is None or (document["namespace_id"], document["audience"]) != (namespace_id, scope) \
                or document["kind"] not in DOCUMENT_KINDS[kind]:
            _deny("document")
        return {"status": "OK", "document": document}

    return read_retry(operation)
