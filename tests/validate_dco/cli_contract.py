"""Static test mixins for validate_dco."""

from __future__ import annotations

from tests._validate_dco_target_support import (
    DCO,
    Path,
    REPOSITORY,
    SCRIPT,
    WORK_DIR,
    api_fixture,
    commit,
    io,
    json,
    mock,
    os,
    sha,
    subprocess,
    sys,
    tempfile,
)
class CliContractPart1:
    def run_main(self, entries: list[dict], *, json_mode: bool = True, token: str | None = "token-value"):
        event, opener = api_fixture(entries)
        stdout = io.StringIO()
        stderr = io.StringIO()
        with tempfile.TemporaryDirectory(dir=WORK_DIR) as temp_dir:
            event_path = Path(temp_dir) / "event.json"
            event_path.write_text(json.dumps(event), encoding="utf-8")
            argv = ["--event-file", str(event_path), "--repository", REPOSITORY]
            if json_mode:
                argv.append("--json")
            env = {} if token is None else {"GITHUB_TOKEN": token}
            code = DCO.main(argv, env=env, opener=opener, stdout=stdout, stderr=stderr)
        return code, stdout.getvalue(), stderr.getvalue()

    def test_json_success_is_one_stdout_envelope(self):
        code, stdout, stderr = self.run_main([commit(1)])
        self.assertEqual(code, 0)
        self.assertEqual(len(stdout.splitlines()), 1)
        self.assertEqual(json.loads(stdout)["status"], "OK")
        self.assertIn("coverage=compare-base-head", stderr)

    def test_json_denial_uses_exit_two_and_stderr_diagnostics(self):
        code, stdout, stderr = self.run_main([commit(1, "unsigned")])
        self.assertEqual(code, 2)
        self.assertEqual(json.loads(stdout)["status"], "DENIED")
        self.assertIn(f"unsigned: {sha(1)}", stderr)

    def test_non_json_success_keeps_stdout_empty(self):
        code, stdout, stderr = self.run_main([commit(1)], json_mode=False)
        self.assertEqual(code, 0)
        self.assertEqual(stdout, "")
        self.assertIn("validate-dco", stderr)

    def test_missing_token_is_exit_one_without_token_echo(self):
        code, stdout, stderr = self.run_main([commit(1)], token=None)
        self.assertEqual(code, 1)
        payload = json.loads(stdout)
        self.assertEqual(payload["error_code"], "TOKEN_MISSING")
        self.assertNotIn("token-value", stdout + stderr)

    def test_argument_error_uses_infrastructure_exit(self):
        stdout = io.StringIO()
        stderr = io.StringIO()
        code = DCO.main(["--json", "--unknown"], env={}, stdout=stdout, stderr=stderr)
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(stdout.getvalue())["error_code"], "ARGUMENT_ERROR")

    def test_unexpected_internal_traceback_requires_explicit_debug(self):
        event, opener = api_fixture([commit(1)])
        with tempfile.TemporaryDirectory(dir=WORK_DIR) as temp_dir:
            event_path = Path(temp_dir) / "event.json"
            event_path.write_text(json.dumps(event), encoding="utf-8")
            base = ["--event-file", str(event_path), "--repository", REPOSITORY, "--json"]
            for debug in (False, True):
                with self.subTest(debug=debug):
                    stdout, stderr = io.StringIO(), io.StringIO()
                    with mock.patch.object(DCO, "validate", side_effect=RuntimeError("fixture failure")):
                        code = DCO.main(
                            [*base, *(["--debug"] if debug else [])],
                            env={"GITHUB_TOKEN": "token-value"},
                            opener=opener,
                            stdout=stdout,
                            stderr=stderr,
                        )
                    payload = json.loads(stdout.getvalue())
                    self.assertEqual(code, 1)
                    self.assertEqual(payload["error_code"], "INTERNAL_ERROR")
                    self.assertIn("RuntimeError", payload["reason"])
                    self.assertEqual("Traceback (most recent call last):" in stderr.getvalue(), debug)

    def test_duplicate_event_key_is_rejected(self):
        stdout = io.StringIO()
        stderr = io.StringIO()
        with tempfile.TemporaryDirectory(dir=WORK_DIR) as temp_dir:
            event_path = Path(temp_dir) / "event.json"
            event_path.write_text('{"number":17,"number":18}', encoding="utf-8")
            code = DCO.main(
                ["--event-file", str(event_path), "--repository", REPOSITORY, "--json"],
                env={"GITHUB_TOKEN": "token-value"},
                stdout=stdout,
                stderr=stderr,
            )
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(stdout.getvalue())["error_code"], "EVENT_JSON_INVALID")

    def test_real_entrypoint_fails_closed_offline(self):
        with tempfile.TemporaryDirectory(dir=WORK_DIR) as temp_dir:
            event_path = Path(temp_dir) / "event.json"
            event_path.write_text("{}", encoding="utf-8")
            env = os.environ.copy()
            env.pop("GITHUB_TOKEN", None)
            process = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPT),
                    "--event-file",
                    str(event_path),
                    "--repository",
                    REPOSITORY,
                    "--json",
                ],
                capture_output=True,
                text=True,
                env=env,
                timeout=10,
                check=False,
            )
        self.assertEqual(process.returncode, 1)
        self.assertEqual(json.loads(process.stdout)["error_code"], "TOKEN_MISSING")
