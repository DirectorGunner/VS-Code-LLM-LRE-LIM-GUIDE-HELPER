"""Isolated Q12 corpus, capacity, shape, and promotion tests."""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from tests._harness import REPO_ROOT, kaizen
from tests._fixture_isolation import inherited_test_root
from kaizen_components.code_vectors.profiles import _profile_spec
from kaizen_components.code_vectors.shard_schema import shard_ddl


WORK_ROOT = inherited_test_root()
# Seeds and reads the workspace's shard DIRECTLY, outside every production path -- the same fixture
# idiom ``tests/vector_atomicity_cases/support.InProcessFunnel.execute`` uses, moved into a subprocess
# because this module drives the CLI end to end and the shard has to be the one the CLI resolves.
#
# It used to route the same statements through ``vector_store.shard_conn`` -> ``vector/exec``, which
# plan task 6.3 removed: ARC-064 bars the funnel from accepting client-supplied SQL, and a test
# harness is exactly the caller that would keep such an endpoint alive. ``FunnelService`` is
# constructed rather than ``turso.connect`` called, so the connection options and the schema seed stay
# the funnel's own.
#
# The caller must stop the funnel first (``_release_shard``): ARC-054's one-opener rule is enforced by
# pyturso itself with a byte-range lock, so a second process gets ``os error 33`` while a daemon holds
# the file. The retry exists because the pidfile is unlinked BEFORE the daemon exits and pyturso does
# not release a closed connection's Windows handle until process exit -- "the pidfile is gone" is
# therefore not yet "the shard is unlocked". Every CLI call below respawns a funnel on demand.
_SHARD_CLIENT = r"""
import json, sys, time
from kaizen_components.vector_funnel import FunnelService
from kaizen_components.vector_registry import corpus_row, shard_file

row = corpus_row("code-vectors")
path = shard_file(row)
deadline = time.monotonic() + 30
while True:
    try:
        service = FunnelService("code-vectors", str(row["corpus_type"]), path)
        break
    except Exception:
        if time.monotonic() >= deadline:
            raise
        time.sleep(0.25)
out = []
try:
    for sql, params in json.load(sys.stdin):
        out.append([list(r) for r in service.conn.execute(sql, tuple(params)).fetchall()])
finally:
    service.close()
print(json.dumps(out))
"""
_STOP_FUNNEL = r"""
from kaizen_components import vector_store
print("stopped" if vector_store.shutdown("code-vectors") else "no-funnel")
"""
_SHARD_OBJECTS = {
    "code_vector_file_profiles",
    "code_vector_line_profiles",
    "code_vector_file_status",
    "code_vector_file_f32",
    "code_vector_line_f32",
    "code_vector_file_f64",
    "code_vector_line_f64",
    "code_vector_build_control",
    "code_vector_storage_calibration",
    "code_vector_capacity_projection",
    "code_vector_build_status_view",
    "code_vector_warning_view",
}


class CodeVectorsStorageTest(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory(dir=WORK_ROOT)
        self.addCleanup(temporary.cleanup)
        self.devroot = Path(temporary.name)
        self.workspace = self.devroot / "project"
        self.workspace.mkdir()
        (self.workspace / "configuration.toml").write_text(
            "schema_version = 1\n\n"
            "[code_vectors]\n"
            'embedding_runtime = "PyTorch"\n'
            'embedding_model = "models/hub/models--Qwen--Qwen3-Embedding-8B"\n'
            'reranker_runtime = "PyTorch"\n'
            'reranker_model = "models/hub/models--Qwen--Qwen3-Reranker-8B"\n',
            encoding="utf-8",
        )
        self.environment = {"DEVROOT": str(self.devroot)}
        rc, payload = kaizen(self.workspace, "K1", env=self.environment)
        self.assertEqual(rc, 0, payload)
        self.addCleanup(self._stop_funnel)

    def _client_env(self) -> dict[str, str]:
        environment = dict(os.environ)
        environment.update(self.environment)
        environment["KAIZEN_REPO_ROOT"] = str(self.workspace)
        return environment

    def _release_shard(self, label: str) -> None:
        """Ask whatever funnel holds this corpus to stop, and wait for its identity to go.

        Used at teardown and before every direct shard access: pyturso enforces ARC-054's one-opener
        rule with a file lock, so nothing else can open the shard while a daemon is serving it.
        """
        subprocess.run(
            [sys.executable, "-c", _STOP_FUNNEL],
            capture_output=True,
            text=True,
            timeout=60,
            cwd=str(REPO_ROOT),
            env=self._client_env(),
        )
        pidfile = (
            self.workspace / "AI" / "runtime" / "orchestration" / "vector"
            / "code-vectors" / "funnel.json"
        )
        deadline = time.monotonic() + 10
        while pidfile.is_file() and time.monotonic() < deadline:
            time.sleep(0.2)
        self.assertFalse(pidfile.is_file(), f"code-vectors funnel survived {label}")

    def _stop_funnel(self) -> None:
        self._release_shard("test teardown")

    def _query(self, sql: str, params: tuple[object, ...] = ()) -> list[tuple[object, ...]]:
        connection = sqlite3.connect(str(self.workspace / "AI" / "db" / "kaizen.db"))
        try:
            return connection.execute(sql, params).fetchall()
        finally:
            connection.close()

    def _execute(self, statements: list[tuple[str, tuple[object, ...]]]) -> None:
        connection = sqlite3.connect(str(self.workspace / "AI" / "db" / "kaizen.db"))
        try:
            for sql, params in statements:
                connection.execute(sql, params)
            connection.commit()
        finally:
            connection.close()

    def _shard(self, statements: list[tuple[str, tuple[object, ...]]]) -> list[list[list[object]]]:
        self._release_shard("a direct shard access")
        wire = [[sql, list(params)] for sql, params in statements]
        process = subprocess.run(
            [sys.executable, "-c", _SHARD_CLIENT],
            input=json.dumps(wire),
            capture_output=True,
            text=True,
            timeout=90,
            cwd=str(REPO_ROOT),
            env=self._client_env(),
        )
        if process.returncode:
            raise AssertionError(process.stderr or process.stdout)
        return json.loads(process.stdout.strip().splitlines()[-1])

    def _seed_inventory(self, source_text: str = "value = 1\n") -> tuple[int, int, str, int]:
        source = self.workspace / "main.py"
        source.write_text(source_text, encoding="utf-8")
        content_sha = hashlib.sha256(source_text.encode("utf-8")).hexdigest()
        line = source_text.rstrip("\n").encode("utf-8")
        line_sha = hashlib.sha256(line).hexdigest()
        checked = "2026-07-29T00:00:00+00:00"
        self._execute([
            (
                "INSERT OR REPLACE INTO verification_code_inventory_state "
                "(state_id,inventory_revision,updated_at) VALUES (1,1,?)",
                (checked,),
            ),
            (
                "INSERT OR REPLACE INTO verification_code_directories "
                "(directory_id,parent_directory_id,path,path_casefold,name,name_casefold,updated_at) "
                "VALUES (1,NULL,'','','','',?)",
                (checked,),
            ),
            (
                "INSERT OR REPLACE INTO verification_code_directories "
                "(directory_id,parent_directory_id,path,path_casefold,name,name_casefold,updated_at) "
                "VALUES (2,1,'project','project','project','project',?)",
                (checked,),
            ),
            (
                "INSERT OR REPLACE INTO verification_code_files "
                "(file_id,directory_id,filename,filename_casefold,total_line_count,"
                "comment_docstring_line_count,code_line_count,content_sha256,metrics_version,last_checked) "
                "VALUES (1,2,'main.py','main.py',1,0,1,?,2,?)",
                (content_sha, checked),
            ),
            (
                "INSERT OR REPLACE INTO verification_code_lines "
                "(line_id,file_id,line_number,content_sha256,character_count,is_blank,"
                "is_comment_docstring,is_code) VALUES (1,1,1,?,?,0,0,1)",
                (line_sha, len(line.decode("utf-8"))),
            ),
        ])
        return 1, 1, content_sha, 1

    def _q12(self, *args: str) -> tuple[int, dict[str, object]]:
        return kaizen(self.workspace, "Q12", *args, env=self.environment)

    def test_model_free_status_and_q12_schema_names(self) -> None:
        rc, payload = self._q12("--action", "status")
        self.assertEqual(rc, 0, payload)
        self.assertEqual(payload["operation"], "Q12")
        self.assertEqual(payload["build"]["state"], "idle")
        registry = self._query(
            "SELECT corpus_id,shard_path FROM vector_corpora WHERE corpus_type='code'"
        )
        self.assertEqual(registry, [("code-vectors", "AI/db/vectors/code-vectors.db")])
        control_objects = {
            row[0]
            for row in self._query("SELECT name FROM sqlite_master")
        }
        self.assertFalse(_SHARD_OBJECTS & control_objects)
        created = {
            match.group(1)
            for statement in shard_ddl("code")
            if (match := __import__("re").search(
                r"CREATE\s+(?:TABLE|VIEW)\s+(?:IF\s+NOT\s+EXISTS\s+)?(\w+)",
                statement,
            ))
        }
        self.assertEqual(created & _SHARD_OBJECTS, _SHARD_OBJECTS)
        self.assertFalse(any(name.startswith("verification_code_") for name in _SHARD_OBJECTS))

    def test_capacity_gate_and_lease_are_q12_owned(self) -> None:
        self._seed_inventory()
        rc, denied = self._q12("--action", "vector-update")
        self.assertEqual(rc, 2, denied)
        self.assertEqual(denied["code"], "DENIED_Q12_CAPACITY_APPROVAL_REQUIRED")
        self.assertEqual(denied["capacity"]["eligible_file_vector_count"], 1)
        self.assertEqual(denied["capacity"]["eligible_line_vector_count"], 1)
        self.assertEqual(denied["capacity"]["eligible_vector_count"], 2)
        self.assertEqual(len(denied["capacity"]["projection_sha256"]), 64)
        self.assertEqual(len(denied["lease_token"]), 32)

        rc, conflict = self._q12("--action", "vector-update")
        self.assertEqual(rc, 2, conflict)
        self.assertEqual(conflict["code"], "DENIED_Q12_BUILD_LEASE_ACTIVE")
        self._shard([(
            "UPDATE code_vector_build_control SET lease_expires_at=? WHERE control_id=1",
            ("2020-01-01T00:00:00+00:00",),
        )])
        rc, resumed = self._q12("--action", "vector-update")
        self.assertEqual(rc, 2, resumed)
        self.assertEqual(resumed["code"], "DENIED_Q12_CAPACITY_APPROVAL_REQUIRED")
        self.assertNotEqual(resumed["lease_token"], denied["lease_token"])
        # Since plan task 7.2 `--action status` is a CONTROL-PLANE read: it answers from the
        # `code_vector_status_projection` row the Q12 lanes write after their own shard transactions,
        # because ARC-063 bars a status read from starting a stopped funnel or prolonging a running
        # one, and the typed read it used to issue did both. The transition that TAKES the lease is
        # `prepare_vector_build`, and since task 7.1 it projects on its own rather than through its
        # caller: `vector_update` does not reach its projection call until generation finishes, and
        # the capacity gate above denies long before that. A build holding a lease is therefore
        # visible here without a funnel being started to find it — measured end to end, not reasoned
        # about, and this is the exact assertion that was inverted while the lane was unwired.
        rc, status = self._q12("--action", "status")
        self.assertEqual(rc, 0, status)
        self.assertEqual(status["build"]["state"], "building")
        self.assertEqual(status["build"]["is_building"], 1)
        self.assertEqual(status["build"]["fenced_inventory_revision"], 1)
        self.assertTrue(status["build"]["lease_expires_at"], status["build"])
        self.assertIs(status["observation"]["evaluated"], True, status["observation"])
        self.assertEqual(status["observation"]["source"], "build")
        # The lease EXPIRY is the operator's fact; the lease TOKEN is a credential and never
        # reaches a durable projection row or the payload rendered from it.
        self.assertNotIn(resumed["lease_token"], json.dumps(status))
        # The shard's own Bell row now rides the observation, which is what makes the projected
        # warning worth having: its subject is the code the corpus reported, not "never observed".
        self.assertEqual([row["code"] for row in status["vector_data_warnings"]],
                         ["vector-maintenance-pending", "vector-status-stale"])
        self.assertEqual(status["vector_data_warnings"][1]["subject"],
                         "vector-capacity-approval-required")
        self._execute([(
            "UPDATE verification_code_inventory_state SET inventory_revision=2 WHERE state_id=1",
            (),
        )])
        # The control revision moved, and no lane has run since, so the projection still describes
        # the moment the lease was taken. Nothing refreshes it and nothing pretends otherwise: the
        # fence the build is holding stays at revision 1 while the control plane reads 2, which is
        # the drift a no-start read exists to disclose rather than resolve.
        rc, stale = self._q12("--action", "status")
        self.assertEqual(rc, 0, stale)
        self.assertEqual(stale["inventory"]["revision"], 2)
        self.assertEqual(stale["inventory"]["applied_revision"], 0)
        self.assertEqual(stale["inventory"]["maintenance_lag"], 2)
        self.assertEqual(stale["build"]["fenced_inventory_revision"], 1,
                         "the observation is a record of an earlier moment, not a fresh read")
        self.assertEqual([row["code"] for row in stale["vector_data_warnings"]],
                         ["vector-inventory-stale", "vector-maintenance-pending",
                          "vector-status-stale"])
        fenced = stale["vector_data_warnings"][0]
        self.assertEqual(fenced["state"], "blocked")
        self.assertEqual(fenced["lease_expires_at"], stale["build"]["lease_expires_at"])
        self.assertEqual(stale["vector_data_warnings"][1]["subject"], "revision 2 applied 0")

    def test_integrity_rejects_wrong_native_vector_shape(self) -> None:
        _file_id, line_id, _file_sha, _revision = self._seed_inventory()
        vector = json.dumps([1.0, *([0.0] * 4095)], separators=(",", ":"))
        now = "2026-07-29T00:00:00+00:00"
        self._shard([
            (
                "INSERT INTO code_vector_line_profiles "
                "(profile_key,profile_id,generator_id,generator_revision,dimensions,storage_type,"
                "context_policy,distance_metric,generator_config_json,profile_sha256,state,"
                "expected_vector_count,committed_vector_count,created_at,updated_at) "
                "VALUES (1,'test','test','v1',4096,'float32','line','cosine','{}',?,'building',1,1,?,?)",
                ("1" * 64, now, now),
            ),
            (
                "INSERT INTO code_vector_line_f32(profile_key,line_id,vector) "
                "VALUES (1,?,vector32(?))",
                (line_id, vector),
            ),
        ])
        stored = self._shard([
            ("SELECT length(vector) FROM code_vector_line_f32 WHERE profile_key=1", ())
        ])
        self.assertEqual(stored[0][0][0], 16_384)
        rc, valid = kaizen(self.workspace, "K1", "--integrity", env=self.environment)
        self.assertEqual(rc, 0, valid)
        self.assertTrue(valid["integrity"]["ok"], valid)

        self._shard([(
            "UPDATE code_vector_line_profiles SET dimensions=2048 WHERE profile_key=1",
            (),
        )])
        rc, invalid = kaizen(self.workspace, "K1", "--integrity", env=self.environment)
        self.assertEqual(rc, 0, invalid)
        self.assertFalse(invalid["integrity"]["ok"])
        shape = next(
            row
            for row in invalid["integrity"]["invariants"]
            if row["invariant"] == "code_vector_native_shape"
        )
        self.assertEqual(shape["violations"], 1)

    def test_promotion_prunes_rollback_payload_and_status(self) -> None:
        file_id, line_id, file_sha, revision = self._seed_inventory()
        vector = json.dumps([1.0, *([0.0] * 4095)], separators=(",", ":"))
        now = "2026-07-29T00:00:00+00:00"
        later = "2026-07-30T00:00:00+00:00"
        statements: list[tuple[str, tuple[object, ...]]] = []
        hashes: dict[str, str] = {}
        for scope in ("file", "line"):
            for key, state in ((1, "active"), (2, "ready")):
                profile_hash = f"{key + (0 if scope == 'file' else 2):064x}"
                hashes[f"{scope}-{key}"] = profile_hash
                statements.append((
                    f"INSERT INTO code_vector_{scope}_profiles "
                    "(profile_key,profile_id,generator_id,generator_revision,dimensions,storage_type,"
                    "context_policy,distance_metric,generator_config_json,profile_sha256,state,"
                    "expected_vector_count,committed_vector_count,validated_inventory_revision,"
                    "created_at,updated_at,validated_at,activated_at) "
                    "VALUES (?,?,?,?,4096,'float32',?,'cosine',?,?,?,1,1,?,?,?,?,?)",
                    (
                        key,
                        f"{scope}-{key}",
                        "Qwen/Qwen3-Embedding-8B",
                        "1" * 40,
                        "whole-file-v1" if scope == "file" else "line-v1",
                        _profile_spec(scope, "1" * 40)["generator_config_json"],
                        profile_hash,
                        state,
                        revision,
                        now,
                        now,
                        now,
                        now if state == "active" else None,
                    ),
                ))
                owner_column = "file_id" if scope == "file" else "line_id"
                owner_id = file_id if scope == "file" else line_id
                statements.append((
                    f"INSERT INTO code_vector_{scope}_f32"
                    f"(profile_key,{owner_column},vector) VALUES (?,?,vector32(?))",
                    (key, owner_id, vector),
                ))
                if scope == "file":
                    statements.append((
                        "INSERT INTO code_vector_file_status "
                        "(profile_key,file_id,source_sha256,token_count,context_limit,state,"
                        "reason_code,last_checked) VALUES (?,?,?,?,32768,'ready',NULL,?)",
                        (key, file_id, file_sha, 4, now),
                    ))
        statements.append((
            "UPDATE code_vector_build_control SET state='awaiting_promotion',"
            "file_profile_key=2,line_profile_key=2,fenced_inventory_revision=?,lease_token='lease',"
            "started_at=?,heartbeat_at=?,lease_expires_at=?,last_error_code=NULL,updated_at=? "
            "WHERE control_id=1",
            (revision, now, now, later, now),
        ))
        self._shard(statements)
        confirmation = hashlib.sha256(json.dumps(
            {
                "file_profile_sha256": hashes["file-2"],
                "line_profile_sha256": hashes["line-2"],
                "inventory_revision": revision,
            },
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")).hexdigest()
        rc, payload = self._q12(
            "--action",
            "profile-promote",
            "--confirm-promotion",
            confirmation,
        )
        self.assertEqual(rc, 0, payload)
        self.assertEqual(payload["state"], "active")
        profiles = self._shard([(
            "SELECT profile_key,state,committed_vector_count,payload_pruned_at IS NOT NULL "
            "FROM code_vector_file_profiles ORDER BY profile_key",
            (),
        )])[0]
        self.assertEqual(profiles, [[1, "retired", 0, 1], [2, "active", 1, 0]])
        status = self._shard([(
            "SELECT profile_key FROM code_vector_file_status ORDER BY profile_key",
            (),
        )])[0]
        self.assertEqual(status, [[2]])


if __name__ == "__main__":
    unittest.main()
