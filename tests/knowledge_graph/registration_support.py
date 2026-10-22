"""Shared pieces of the manage graph tests: the verb namespaces, file digests and folder listings, the patch that selects a scratch project, and the identifier resolution check."""

import hashlib
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from kaizen_components.graph.knowledge import project
from kaizen_components.manage import graph_service as service

SEARCH = SimpleNamespace(family="manage", area="graph", verb="search")
RETURN = SimpleNamespace(family="manage", area="graph", verb="return")
SELECT = SimpleNamespace(family="manage", area="graph", verb="select")
REBUILD = SimpleNamespace(family="manage", area="graph", verb="rebuild")


def sha256_of(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def entries(base):
    """Every entry under a folder, the folder itself included, by relative POSIX path: whether it is a folder, its size,
    its modification time and, for a file, its sha256."""
    listed = {}
    for path in [base, *sorted(base.rglob("*"))]:
        status = path.lstat()
        listed[path.relative_to(base).as_posix()] = (path.is_dir(), status.st_size, status.st_mtime_ns, sha256_of(path) if path.is_file() else None)
    return listed


def selected_project(test, devroot):
    """Patch the graph project context, for the rest of the test, to select the project whose code folder is
    devroot/app and whose Kaizen folder is devroot/PROJECTS/Kaizen_app, made here, so every graph lies in scratch."""
    source, data = devroot / "app", devroot / "PROJECTS" / "Kaizen_app"
    data.mkdir(parents=True)
    patcher = patch.multiple(project, SOURCE_ROOT=source, DATA_ROOT=data)
    patcher.start()
    test.addCleanup(patcher.stop)
    return source, data


class IdentifierResolution(unittest.TestCase):
    def test_source_ids_reach_the_read_layer_exactly(self):
        connection = SimpleNamespace(close=Mock())
        selected = SimpleNamespace(root=Path("."), facts=lambda: {"checkout_id": "fixture"})
        settings = {"rows_limit": 200}
        identifier = "pkg/core.py::helper"
        with patch.object(service, "located", return_value=(connection, {"path": "fixture"})), \
                patch.object(service.reads, "search", return_value={}) as search, \
                patch.object(service.reads, "retrieve", return_value={}) as retrieve:
            service.search(SEARCH, {"--id": identifier}, settings, selected)
            service.retrieve(RETURN, {"--id": identifier}, settings, selected)
        self.assertEqual(search.call_args.kwargs["anchor"], identifier)
        retrieve.assert_called_once_with(connection, selected.root, settings, identifier, revision=None)
        self.assertEqual(connection.close.call_count, 2)
