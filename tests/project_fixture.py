"""Scratch Kaizen and DEVROOT roots for the project tests, which run the real kaizen.py as a child process.

ScratchRoots(base) makes, under base, a scratch tool root holding db/, runtime/, and docs/ with the four pages
initialize copies into a project, and configuration.toml, which every setting is read from, all copied from this
repository; and a scratch DEVROOT holding PROJECTS/. Every command runs this repository's kaizen.py by path with KAIZEN
and DEVROOT naming the scratch roots, so no command reads or writes the repository's own records. Git discovery in the
children stops at the base, as it stops above a real DEVROOT, so a git-less code folder is never read as part of this
repository. scratch_base places the base in the test run's fixture root, inside the run's work folder, and removes it
when the test ends.

Run as a script, this module is the git start probe: project_fixture.py <record> <script> <argument>... appends one
line to record for every git process the process starts, then runs the script as its main module.
"""

from __future__ import annotations

import json
import os
import runpy
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

REPOSITORY = Path(__file__).resolve().parents[1]
KAIZEN_PY = REPOSITORY / "kaizen.py"
SEEDED_PAGES = ("DEFINITIONS.md", "DB_SCHEMA_KAIZEN.md", "DB_SCHEMA_VECTOR.md", "COMPACTION.md")
GIT_IDENTITY = ("-c", "user.name=scratch", "-c", "user.email=scratch@example.invalid")
FLAGS = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0


def scratch_base(test: unittest.TestCase, prefix: str = "project-") -> Path:
    """A folder in the run's fixture root, which lies in the run's work folder, removed when the test ends."""

    temporary = tempfile.TemporaryDirectory(dir=os.environ["KAIZEN_TEST_FIXTURE_ROOT"], prefix=prefix)
    test.addCleanup(temporary.cleanup)
    return Path(temporary.name).resolve()


def record_git_starts(record: Path) -> None:
    """Append to record the command of every process this process starts through subprocess whose program is git.
    The audit event carries the command line on Windows and the argument list elsewhere."""

    def hook(event: str, arguments: tuple[Any, ...]) -> None:
        if event != "subprocess.Popen":
            return
        executable, command = arguments[0], arguments[1]
        if isinstance(command, (list, tuple)):
            line = " ".join(os.fsdecode(part) for part in command)
            program = executable or (command[0] if command else "")
        else:
            line = os.fsdecode(command)
            program = executable or (line[1:].split('"', 1)[0] if line.startswith('"') else line.split(" ", 1)[0])
        if Path(os.fsdecode(program)).stem.lower() == "git":
            with open(record, "a", encoding="utf-8") as stream:
                stream.write(line + "\n")

    sys.addaudithook(hook)


class ScratchRoots:
    """A scratch tool root and a scratch DEVROOT under one base."""

    def __init__(self, base: Path) -> None:
        self.base = Path(base)
        self.tool = self.base / "kaizen"
        self.devroot = self.base / "devroot"
        self.projects = self.devroot / "PROJECTS"
        for folder in (self.tool / "db", self.tool / "runtime", self.tool / "docs", self.projects):
            folder.mkdir(parents=True)
        for page in SEEDED_PAGES:
            if page != "DEFINITIONS.md":
                shutil.copyfile(REPOSITORY / "docs" / page, self.tool / "docs" / page)
        self.seed_definition()
        shutil.copyfile(REPOSITORY / "configuration.toml", self.tool / "configuration.toml")

    def seed_definition(self) -> None:
        from kaizen_components.doctrine.document_operations import render_document_marker
        from kaizen_components.doctrine.exact_packets import packet_fields, render_packet
        from kaizen_components.doctrine.integrity_manifest import item_entry, render_manifest
        from tests.test_portable_metadata import metadata

        body = "A bounded unit of retained information.\r\n"
        fields = packet_fields(entity_id="definition_record", kind="definition", body=body, term="Record",
            metadata={"semantic_key": "record", "category": "general"}, predecessor=None,
            placement={"document_id": "definitions", "display_id": "DIC-001", "order": 1})
        header = render_document_marker(metadata(document_id="definitions", kind="definitions"))
        navigation = "\n# Definitions\n\n[Definitions](DEFINITIONS.md) · [Tool rules](KAIZEN_governance.md) · [Critical rules](RULES_critical.md)\n\n".encode()
        (self.tool / "docs/DEFINITIONS.md").write_bytes(header + navigation + render_packet("definition", fields, body))
        (self.tool / "docs/doctrine_manifest.json").write_bytes(render_manifest({"definitions": {
            fields["entity_id"]: item_entry(fields)}}))

    def environment(self, **changes: str | None) -> dict[str, str]:
        """The children's environment: the scratch roots, UTF-8 output, no bytecode written, and git discovery stopped
        at the base. A change of None removes that variable."""

        environment = {**os.environ, "KAIZEN": str(self.tool), "DEVROOT": str(self.devroot),
                       "PYTHONIOENCODING": "utf-8", "PYTHONDONTWRITEBYTECODE": "1",
                       "GIT_CEILING_DIRECTORIES": str(self.base)}
        for name, value in changes.items():
            if value is None:
                environment.pop(name, None)
            else:
                environment[name] = value
        return environment

    def git(self, folder: Path, *arguments: str) -> str:
        """One git command in folder, which may write the repository; its standard output, stripped."""

        done = subprocess.run(["git", *GIT_IDENTITY, "-C", str(folder), *arguments], capture_output=True, text=True,
                              encoding="utf-8", env=self.environment(), creationflags=FLAGS, timeout=120)
        if done.returncode != 0:
            raise AssertionError(f"git {' '.join(arguments)} exited {done.returncode}: {done.stderr.strip()}")
        return done.stdout.strip()

    def code_folder(self, name: str, git: bool = True) -> Path:
        """A code folder in the scratch DEVROOT holding one file, a git repository with one commit when git is true."""

        folder = self.devroot / name
        folder.mkdir()
        (folder / "app.py").write_bytes(b"print('scratch project')\n")
        if git:
            self.git(folder, "init", "--quiet", "--initial-branch=main")
            self.git(folder, "add", "app.py")
            self.git(folder, "commit", "--quiet", "-m", "first")
        return folder

    def run(self, cwd: Path, *argv: str, environment: dict[str, str] | None = None,
            git_starts: Path | None = None) -> tuple[dict[str, Any], int]:
        """kaizen.py argv --output_json as a child process in cwd: its JSON answer, from standard output or, for a
        refusal, standard error, and its exit code. With git_starts, kaizen.py runs inside the git start probe, which
        appends to that file one line for every git process the command starts."""

        probe = [] if git_starts is None else [str(Path(__file__).resolve()), str(git_starts)]
        done = subprocess.run([sys.executable, "-B", *probe, str(KAIZEN_PY), *argv, "--output_json"], cwd=str(cwd),
                              capture_output=True, text=True, encoding="utf-8", errors="replace",
                              env=self.environment() if environment is None else environment,
                              stdin=subprocess.DEVNULL, creationflags=FLAGS, timeout=600)
        for stream in (done.stdout, done.stderr):
            start = stream.find("{")
            if start < 0:
                continue
            try:
                answer = json.loads(stream[start:])
            except ValueError:
                continue
            if isinstance(answer, dict):
                return answer, done.returncode
        raise AssertionError(f"kaizen.py {' '.join(argv)} exited {done.returncode} without a JSON answer:\n"
                             f"{done.stdout[-2000:]}\n{done.stderr[-2000:]}")

    def reconcile(self) -> dict[str, Any]:
        """manage database reconcile in the scratch tool root, which makes its control database."""

        answer, code = self.run(self.tool, "manage", "database", "reconcile")
        if code != 0 or answer.get("status") != "OK":
            raise AssertionError(f"scratch reconcile exited {code}: {answer}")
        return answer


if __name__ == "__main__":
    # The script's folder replaces this module's at the front of sys.path, as running the script by path places it.
    record_git_starts(Path(sys.argv[1]))
    script = Path(sys.argv[2])
    sys.argv[:] = [str(script), *sys.argv[3:]]
    sys.path[0] = str(script.parent)
    runpy.run_path(str(script), run_name="__main__")
