"""Route instruction maintenance and readiness through completed portable publications."""

from uuid import uuid4

from ..db import fetch_one
from ..paths import DATA_ROOT
from .machine_rule_sources import read_machine_sources
from .publication_maintenance import disclosure_status, maintain_publication
from .source_configuration import load_source_configuration


def configuration():
    return load_source_configuration(DATA_ROOT)


def portable_configuration():
    row = fetch_one("SELECT 1 FROM doctrine_publication_event WHERE state='completed' LIMIT 1")
    if row is None:
        return None
    config = configuration()
    selected = fetch_one("SELECT 1 FROM doctrine_publication p JOIN doctrine_publication_event e "
                         "ON e.request_id=p.request_id WHERE p.namespace_id=? AND e.state='completed' "
                         "AND json_extract(p.request_json,'$.scope')='project' LIMIT 1", (config.namespace_id,))
    return config if selected else None


def bootstrap_operation(*, check):
    config = configuration()
    if check:
        return disclosure_status(root=DATA_ROOT, config=config)
    return maintain_publication(request_id="disclosure_" + uuid4().hex, root=DATA_ROOT, config=config, noun="rules")


def readiness():
    result = {}
    config = portable_configuration()
    if config is not None:
        state = disclosure_status(root=DATA_ROOT, config=config)
        result["doctrine_drift"] = state.get("drift", [])
        if "template_drift" in state:
            result["doctrine_template_drift"] = state["template_drift"]
        if state["pending_recovery"]:
            result["doctrine_pending_recovery"] = state["pending_recovery"]
    machine = read_machine_sources()
    if machine.state not in ("missing", "empty"):
        result.update(machine.status())
    return result
