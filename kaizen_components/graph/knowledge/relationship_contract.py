"""The persisted source graph contract: source nodes, containment and evidenced calls."""

from kaizen_components.message_display import exception

VERSION = 1
NODE_KINDS = frozenset({"package", "file", "class", "function", "section"})


class ContractMismatch(ValueError):
    """The stored graph must be reconciled before it can serve the current contract."""


def validate_payload(data, accounting=()):
    """Reject an invalid candidate before any staging or published file is replaced."""
    if data["snapshot"].get("relationship_version") != VERSION:
        raise exception(ContractMismatch, 'runtime.manage.graph.contract.version')
    nodes = {row["id"]: row for row in data["nodes"]}
    for node in nodes.values():
        if node["kind"] not in NODE_KINDS or (node["parent"] is not None and node["parent"] not in nodes):
            raise exception(ContractMismatch, 'runtime.manage.graph.contract.node')
        if any(row.get("kind") not in NODE_KINDS for row in node.get("text", [])):
            raise exception(ContractMismatch, 'runtime.manage.graph.contract.variants')
        if any(row[0] != "calls" for row in node.get("un", [])):
            raise exception(ContractMismatch, 'runtime.manage.graph.contract.unresolved')
    for edge in data["edges"]:
        if (edge["type"] != "calls" or edge["ev"] != "static" or edge["st"] not in ("resolved", "candidate")
                or edge["s"] not in nodes or edge["t"] not in nodes):
            raise exception(ContractMismatch, 'runtime.manage.graph.contract.relationships')
        if not edge["sites"] or any(site.get("st") not in ("resolved", "candidate") for site in edge["sites"]):
            raise exception(ContractMismatch, 'runtime.manage.graph.contract.sites')
    for row in [data["stats"], *data["revisions"], *accounting]:
        for name in ("types", "edges", "sites", "unresolved_sites"):
            value = row.get(name)
            if isinstance(value, dict) and set(value) - {"calls"}:
                raise exception(ContractMismatch, 'runtime.manage.graph.contract.accounting')
        for name in ("kinds", "nodes"):
            value = row.get(name)
            if isinstance(value, dict) and set(value) - NODE_KINDS:
                raise exception(ContractMismatch, 'runtime.manage.graph.contract.kinds')
