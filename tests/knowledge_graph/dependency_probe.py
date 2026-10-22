"""A child-process probe of the optional dependencies: which node executable the PATH resolves, the compiler status
under the harness's engine root, a build of a scratch repository holding the fixture's TypeScript project with the
language coverage the report carries, and two reads over the built store, printed as one JSON line. test_dependencies.py
runs it under an environment overlay whose PATH holds no node. Usage: dependency_probe.py <out dir>"""
import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from kaizen_components import paths  # noqa: E402
from kaizen_components.graph.knowledge import reads, typescript  # noqa: E402
from tests.knowledge_graph import graph_fixture as fixture  # noqa: E402


def main(out):
    repository = fixture.sample_repository()
    try:
        repository.write(fixture.TYPESCRIPT_PROJECT)
        status = typescript.compiler_status(paths.ENGINE_ROOT)
        report, _ = fixture.build_graph(repository, out, render=None)
        conn = fixture.open_store(out)
        try:
            answer = reads.search(conn, repository.root, fixture.SETTINGS, query="greet")
            node = reads.retrieve(conn, repository.root, fixture.SETTINGS, "extension/src/main.ts")["node"]
        finally:
            conn.close()
    finally:
        repository.close()
    print(json.dumps({"which_node": shutil.which("node"), "status": status, "build_status": report["status"], "typescript": report["typescript"],
                      "revision_typescript": report["revisions"][-1]["typescript"], "extractor": report["extractor"],
                      "seed": {"rule": answer["seed"]["rule"], "node": answer["seed"]["node"]["id"] if answer["seed"]["node"] else None},
                      "file_method": node["method"]}))
    return 0


if __name__ == "__main__":
    assert len(sys.argv) == 2, __doc__
    sys.exit(main(Path(sys.argv[1])))
