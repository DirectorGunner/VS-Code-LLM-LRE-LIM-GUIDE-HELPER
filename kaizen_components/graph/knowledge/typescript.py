"""The bridge to the TypeScript compiler, under one policy that keeps harness tooling apart from project inputs. Harness
tooling: node from the PATH, the compiler the harness's tracked vscode_ext/package.json and its lockfile declare,
installed under vscode_ext/node_modules of the engine root, and ts_extract.js beside this module. Project inputs: every
tsconfig.json the revision carries outside node_modules, read by the compiler's own configuration parser with its
include, exclude, files and extends, and the revision's TypeScript, JavaScript and configuration files, served from the
revision's content; the analyzed project's installed node_modules are read from disk for module resolution only, never
run, installed or written, and nothing read from them becomes a repository node. A file several configurations match
belongs to the nearest one, and each configuration with files of its own becomes one program, in which a call into a
file another configuration owns binds to that file's definition. Per revision the bridge writes an exchange file under
the staging directory, runs ts_extract.js over it through node, ended at EXTRACT_SECONDS with a run that fails, cannot
start or does not finish kept as the revision's failure, turns its rows into symbols and calls with their binding status and reason, and reports every configuration with its status, file count
and failures, a configuration file discovery does not read included. Without node or the compiler the bridge is absent
and the build reports the gap, so TypeScript files fall back to the pattern extractor and are counted as such, as are
the declaration files, which only inform resolution, and a file no configuration owns. The exchange files are removed
after each run and their removal is verified."""
import json
import posixpath
import re
import shutil
import subprocess
from pathlib import Path

from kaizen_components.json_text import json_text
from ...paths import ENGINE_ROOT, shown_error
from .inputs import language
from kaizen_components.message_display import capture, exception

EXCHANGE = ("ts_input.json", "ts_output.json")
TYPESCRIPT_DIR = "vscode_ext/node_modules/typescript"
CONFIG_NAME = "tsconfig.json"
UNREAD_CONFIG = re.compile(r"tsconfig\..+\.json|jsconfig\.json")
CONTEXT_LANGUAGES = ("typescript", "javascript", "config")
STDERR_TEXT = 2000
EXTRACT_SECONDS = 600
NO_FILES = "no TypeScript file of the revision is matched by this configuration and owned by it rather than by a nearer one"
UNREAD_TSCONFIG = "only files named tsconfig.json are read as configurations, so the files only this one covers fall back to the line patterns"
UNREAD_JSCONFIG = "a JavaScript configuration; JavaScript is read by the line patterns"
RUN_FAILED = "the compiler run over the revision failed; the revision's failures carry its error"


def outside_node_modules(path):
    return "node_modules" not in path.split("/")


def configuration_row(config, status, files, reason, failures=0):
    return {"config": config, "status": status, "files": files, "failures": failures, "reason": reason}


def configurations(revision):
    """The tsconfig.json files a revision carries outside node_modules, in path order."""
    return sorted(path for path in revision.parsed if posixpath.basename(path) == CONFIG_NAME and outside_node_modules(path))


def unread_configurations(revision):
    """A row for every configuration file discovery does not read: a tsconfig under another name, which only a project
    reference or a build script names, and a jsconfig."""
    return [configuration_row(path, "not discovered", None, UNREAD_JSCONFIG if posixpath.basename(path) == "jsconfig.json" else UNREAD_TSCONFIG)
            for path in sorted(revision.parsed) if UNREAD_CONFIG.fullmatch(posixpath.basename(path)) and outside_node_modules(path)]


def unrun_configurations(revision, reason):
    """The configuration rows of a revision extracted without the bridge, each discovered one not run for the reason."""
    return [configuration_row(path, "not run", None, reason) for path in configurations(revision)] + unread_configurations(revision)


def compiler_status(harness_root, node="node"):
    """Whether TypeScript extraction can run under the compiler policy: node on the PATH, and the compiler installed at
    vscode_ext/node_modules/typescript of the harness root, not of the analyzed project. A found tool is named, node by
    the executable name it was sought under and the compiler relative to the harness root; a missing one gives its
    reason."""
    found = shutil.which(node) is not None
    compiler = (Path(harness_root) / TYPESCRIPT_DIR / "lib" / "typescript.js").is_file()
    reasons = []
    if not found:
        reasons.append(f"no {node} executable on the PATH")
    if not compiler:
        reasons.append(f"no compiler at {TYPESCRIPT_DIR} of the harness; install the harness extension's declared node packages")
    return {"available": not reasons, "node": node if found else None, "compiler_dir": TYPESCRIPT_DIR if compiler else None, "reason": "; ".join(reasons) or None}


class TypeScriptBridge:
    """Runs the compiler-backed extractor over one revision's TypeScript configurations and applies its rows to the
    revision; the root is the analyzed project's, whose node_modules module resolution reads."""

    def __init__(self, root, work_dir, node="node", typescript_dir=None):
        self.root = Path(root)
        self.work = work_dir
        self.node = node
        self.typescript_dir = Path(typescript_dir) if typescript_dir is not None else ENGINE_ROOT / TYPESCRIPT_DIR
        self.script = Path(__file__).resolve().parent / "ts_extract.js"
        self.version = None
        self.runs = 0
        self.failures = []

    def __call__(self, revision):
        """Extract the revision's configurations and put their rows on the revision; the set of files the compiler
        handled, empty when no configuration applies or the run failed, in which case the failure is kept on the bridge
        and on the revision and every TypeScript file falls back."""
        configs = configurations(revision)
        unread = unread_configurations(revision)
        candidates = [path for path in revision.paths if language(path) == "typescript" and not path.endswith(".d.ts") and path in revision.parsed and outside_node_modules(path)]
        if not configs or not candidates:
            revision.typescript_configurations = [configuration_row(path, "no files", 0, NO_FILES) for path in configs] + unread
            return set()
        context = {path: revision.blobs[path].decode("utf-8", "replace") for path in revision.paths
                   if path in revision.parsed and language(path) in CONTEXT_LANGUAGES and outside_node_modules(path)}
        payload = {"root": self.root.as_posix(), "typescript_dir": self.typescript_dir.as_posix(), "context": context,
                   "configs": [{"config": path, "dir": posixpath.dirname(path)} for path in configs], "candidates": candidates}
        self.work.mkdir(parents=True, exist_ok=True)
        input_path, output_path = self.work / EXCHANGE[0], self.work / EXCHANGE[1]
        input_path.write_text(json_text(payload), encoding="utf-8", newline="\n")
        try:
            try:
                completed = subprocess.run([self.node, str(self.script), str(input_path), str(output_path)], capture_output=True, text=True, encoding="utf-8",
                                           check=False, timeout=EXTRACT_SECONDS)
            except subprocess.TimeoutExpired:
                return self.failed(revision, configs, unread, f"ts_extract.js did not finish within {EXTRACT_SECONDS} seconds")
            except OSError as error:
                return self.failed(revision, configs, unread, f"ts_extract.js could not run: {type(error).__name__}: {shown_error(error)}")
            if completed.returncode != 0:
                return self.failed(revision, configs, unread, f"ts_extract.js exited {completed.returncode}: {completed.stderr[-STDERR_TEXT:]}")
            result = json.loads(output_path.read_text(encoding="utf-8"))
        finally:
            for path in (input_path, output_path):
                if path.exists():
                    path.unlink()
                if path.exists():
                    raise exception(RuntimeError, 'runtime.manage.graph.typescript.exchange', path=capture(path))
        self.version = result["version"]
        self.runs += 1
        revision.typescript_configurations = result["configurations"] + unread
        return self.apply(revision, result)

    def failed(self, revision, configs, unread, error):
        """Keep a failed compiler run on the bridge and on the revision with every configuration marked failed; no file
        was handled, so every TypeScript file falls back."""
        failure = {"path": configs[0], "error": error}
        self.failures.append(failure)
        revision.failures.append(failure)
        revision.typescript_configurations = [configuration_row(path, "failed", None, RUN_FAILED, failures=1) for path in configs] + unread
        return set()

    def apply(self, revision, result):
        for rel, name, kind, parent, line, doc, names in result["symbols"]:
            symbol = revision.add_symbol(rel, name, kind, parent)
            revision.set_text(symbol, doc, names)
        for owner, targets, status, reason, rule, line, text, callee in result["calls"]:
            revision.count_call("typescript", status, reason, rule)
            if status == "unresolved":
                revision.unresolved_site(owner, "calls", line, callee, reason, [])
                continue
            for target in targets:
                revision.add_site(owner, target, "calls", "static", status, line, text, rule, [t for t in targets if t != target], callee)
        for rel, error in result["failures"]:
            revision.failures.append({"path": rel, "error": error})
        return set(result["handled"])
