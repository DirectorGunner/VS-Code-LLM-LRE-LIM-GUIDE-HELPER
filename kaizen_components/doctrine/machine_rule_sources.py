"""Read installation-local machine instructions and report identity mismatches without writes."""

from dataclasses import dataclass
from pathlib import Path
import stat

from ..denials import KaizenDenied
from ..paths import ENGINE_ROOT
from . import machine_identity
from .portable_discovery import PortableDocument, discover_sources
from .source_configuration import SourceConfiguration, confined_path

MACHINE_RULE_DIRECTORY = "user/files/machine_rules"
MACHINE_RULE_NAMESPACE = "installation_machine_rules"
DEFAULT_MACHINE_RULE_FILE = MACHINE_RULE_DIRECTORY + "/machine_rules.md"
TEXT = {
    "mismatch": "machine rule identity differs from this machine; the user decides how to handle the files",
    "unreadable": "restore read access to the machine rule directory or its marked UTF-8 files",
}


@dataclass(frozen=True)
class MachineSources:
    state: str
    documents: tuple[PortableDocument, ...] = ()
    findings: tuple[dict, ...] = ()

    def status(self) -> dict:
        """Bounded status omits private prose and actual machine digests."""
        result: dict[str, object] = {"machine_rules": self.state, "directory": MACHINE_RULE_DIRECTORY}
        if self.findings:
            result["findings"] = list(self.findings)
        return result


def read_machine_sources(*, installation_root: Path | None = None, identity_reader=None) -> MachineSources:
    root = ENGINE_ROOT if installation_root is None else Path(installation_root)
    directory = confined_path(root, MACHINE_RULE_DIRECTORY)
    try:
        attributes = directory.stat()
    except FileNotFoundError:
        return MachineSources("missing")
    except OSError:
        return MachineSources("unreadable", findings=({"required_action": TEXT["unreadable"]},))
    if not stat.S_ISDIR(attributes.st_mode):
        return MachineSources("unreadable", findings=({"required_action": TEXT["unreadable"]},))
    config = SourceConfiguration(namespace_id=MACHINE_RULE_NAMESPACE, source_roots=(MACHINE_RULE_DIRECTORY,),
                                  exclusions=(".git", "node_modules"), scope="machine")
    try:
        documents = discover_sources(root, config)
        if not documents:
            return MachineSources("empty")
        current = (identity_reader or machine_identity.machine_id_hash)()
    except KaizenDenied as error:
        return MachineSources("unavailable", findings=({"code": error.code,
                             "required_action": error.fields["required_action"]},))
    mismatches = tuple({"source_doc": document.path, "kind": "machine_identity_mismatch",
                        "required_action": TEXT["mismatch"]}
                       for document in documents if document.metadata["machine_id"] != current)
    return MachineSources("mismatch" if mismatches else "matched", documents, mismatches)
