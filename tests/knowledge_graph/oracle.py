"""Independent resolver evidence from Python's symtable and traced call pairs. Each selected fixture runs with file I/O stubbed, so checking callers never performs its declared reads or writes. Fixtures live under the supplied run directory and are removed after execution. Usage: oracle.py <cases.json> <run dir> <out.json>"""
import ast
import builtins
import importlib
import inspect
import io
import json
import pathlib
import shutil
import symtable
import sys
from pathlib import Path


def sources_of(case):
    """The case's sources as text: a source given as a list of lines is joined, so a long fixture stays readable."""
    return {path: "\n".join(text) if isinstance(text, list) else text for path, text in case["sources"].items()}


def evaluate(node, namespace):
    """Run one entry statement of a case over the module's namespace: names, attributes, calls, constants and lists,
    the whole grammar the entries use, without handing text to the interpreter."""
    if isinstance(node, ast.Expr):
        return evaluate(node.value, namespace)
    if isinstance(node, ast.Name):
        return namespace[node.id]
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, ast.List):
        return [evaluate(element, namespace) for element in node.elts]
    if isinstance(node, ast.Attribute):
        return getattr(evaluate(node.value, namespace), node.attr)
    if isinstance(node, ast.Call):
        return evaluate(node.func, namespace)(*[evaluate(argument, namespace) for argument in node.args])
    raise ValueError(f"unsupported entry syntax {type(node).__name__}")


def scope_kind(source, filename, path_names, name):
    table = symtable.symtable(source, filename, "exec")
    for step in path_names:
        table = next(child for child in table.get_children() if child.get_name() == step)
    symbol = table.lookup(name)
    if symbol.is_parameter():
        return "parameter"
    if symbol.is_imported():
        return "imported"
    if symbol.is_namespace():
        return "definition"
    if symbol.is_local() and symbol.is_assigned():
        return "local"
    if symbol.is_global():
        return "global"
    if symbol.is_free():
        return "free"
    return "unknown"


def module_names(sources):
    names = set()
    for path in sources:
        if path.endswith(".py"):
            dotted = path[:-3].replace("/", ".")
            dotted = dotted[:-9] if dotted.endswith(".__init__") else dotted
            parts = dotted.split(".")
            for cut in range(1, len(parts) + 1):
                names.add(".".join(parts[:cut]))
    return names


def patches():
    """Prevent fixture file I/O while preserving the return shapes its call entry needs."""
    def read(self, *args, **kwargs):
        return "{}"

    def write(self, *args, **kwargs):
        return 0

    def fake_open(*args, **kwargs):
        return io.StringIO("{}")

    def fake_copy(src, dst, *args, **kwargs):
        return dst

    table = [(pathlib.Path, "write_text", write), (pathlib.Path, "write_bytes", write), (pathlib.Path, "read_text", read),
             (pathlib.Path, "read_bytes", read), (pathlib.Path, "open", fake_open), (builtins, "open", fake_open),
             (shutil, "copy", fake_copy), (shutil, "copy2", fake_copy), (shutil, "copyfile", fake_copy), (shutil, "move", fake_copy)]
    saved = [(owner, name, getattr(owner, name)) for owner, name, _ in table]
    for owner, name, replacement in table:
        setattr(owner, name, replacement)
    return saved


def restore(saved):
    for owner, name, original in saved:
        setattr(owner, name, original)


def call_sites(source):
    """Every call expression of a module keyed by the line and column its expression ends at, where the interpreter
    places the end of the call's instruction, with the line the call starts on, the resolver's line of a site, and its
    callee spelled as ast.unparse spells it, the resolver's spelling of a site's callee."""
    return {(node.end_lineno, node.end_col_offset): (node.lineno, ast.unparse(node.func)) for node in ast.walk(ast.parse(source)) if isinstance(node, ast.Call)}


def trace_case(case, run_dir):
    case_dir = run_dir / case["name"]
    for path, text in case["sources"].items():
        target = case_dir / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8", newline="\n")
    base = case_dir.resolve()
    prefix = str(base).lower()
    sites = {path: call_sites(text) for path, text in case["sources"].items() if path.endswith(".py")}
    files, positions = {}, {}
    calls, pairs, error = set(), set(), None

    def located(code):
        """The case file a code object runs from and its qualified name in the resolver's separators, or None for code
        outside the case."""
        if code.co_filename not in files:
            resolved = Path(code.co_filename).resolve() if code.co_filename else None
            inside = resolved is not None and str(resolved).lower().startswith(prefix)
            files[code.co_filename] = resolved.relative_to(base).as_posix() if inside else None
        if files[code.co_filename] is None:
            return None
        return files[code.co_filename], code.co_qualname.replace(".<locals>.", "::").replace(".", "::")

    def profile(frame, event, arg):
        """Each frame of the case's code that starts is a function that ran; one that is a function, not a module or
        class body, called from the case's own code is also a pair, its call site read from the caller's instruction."""
        if event != "call":
            return
        place = located(frame.f_code)
        if place is None:
            return
        callee = f"{place[0]}::{place[1]}"
        calls.add(callee)
        caller = frame.f_back
        origin = located(caller.f_code) if caller is not None and frame.f_code.co_flags & inspect.CO_OPTIMIZED else None
        if origin is None:
            return
        if caller.f_code not in positions:
            positions[caller.f_code] = list(caller.f_code.co_positions())
        start, end, _, end_column = positions[caller.f_code][caller.f_lasti // 2]
        line, spelling = sites.get(origin[0], {}).get((end, end_column), (start, None))
        pairs.add((origin[0] if origin[1] == "<module>" else f"{origin[0]}::{origin[1]}", line, spelling, callee))

    for name in module_names(case["sources"]):
        sys.modules.pop(name, None)
    importlib.invalidate_caches()
    sys.path.insert(0, str(base))
    saved = patches()
    sys.setprofile(profile)
    try:
        module = importlib.import_module(case["entry"]["module"])
        for statement in ast.parse(case["entry"]["call"]).body:
            evaluate(statement, module.__dict__)
    except Exception as failure:
        error = f"{type(failure).__name__}: {failure}"
    finally:
        sys.setprofile(None)
        restore(saved)
        sys.path.remove(str(base))
        for name in module_names(case["sources"]):
            sys.modules.pop(name, None)
    shutil.rmtree(case_dir)
    assert not case_dir.exists(), f"case dir survived {case_dir}"
    calls.discard(f"{case['entry']['module'].replace('.', '/')}.py::<module>")
    ordered = sorted(pairs, key=lambda pair: (pair[0], pair[1] or 0, pair[2] or "", pair[3]))
    return {"calls": sorted(c for c in calls if not c.endswith("::<module>")), "pairs": [list(pair) for pair in ordered], "error": error}


def results_text(data):
    """Keep small case objects on one line and expand longer cases for readable evidence."""
    rows = []
    for name, result in data["cases"].items():
        label = "    " + json.dumps(name) + ": "
        row = label + json.dumps(result)
        if len(row) > 499:
            row = label + json.dumps(result, indent=2).replace("\n", "\n    ")
        rows.append(row)
    return "{\n  \"python\": " + json.dumps(data["python"]) + ",\n  \"cases\": {\n" + ",\n".join(rows) + "\n  }\n}\n"


def main(cases_path, run_dir, out_path):
    sys.dont_write_bytecode = True
    cases = json.loads(Path(cases_path).read_text(encoding="utf-8"))["cases"]
    run_dir = Path(run_dir)
    run_dir.mkdir(parents=True, exist_ok=True)
    results = {}
    for raw in cases:
        case = {**raw, "sources": sources_of(raw)}
        result = {"symtable": [], "trace": None}
        for check in case.get("symtable", []):
            kind = scope_kind(case["sources"][check["module"]], check["module"], check["scope"], check["name"])
            result["symtable"].append({**check, "oracle": kind, "agrees": kind == check["expect"]})
        if case.get("entry"):
            result["trace"] = trace_case(case, run_dir)
        results[case["name"]] = result
    remaining = list(run_dir.iterdir())
    assert not remaining, f"run dir not empty {remaining[:3]}"
    run_dir.rmdir()
    assert not run_dir.exists(), "run dir removed"
    Path(out_path).write_text(results_text({"python": sys.version.split()[0], "cases": results}), encoding="utf-8", newline="\n")
    disagreements = [(name, c) for name, r in results.items() for c in r["symtable"] if not c["agrees"]]
    errors = [(name, r["trace"]["error"]) for name, r in results.items() if r["trace"] and r["trace"]["error"]]
    print(f"oracle: cases={len(results)} symtable checks={sum(len(r['symtable']) for r in results.values())} disagreements={len(disagreements)} traced={sum(1 for r in results.values() if r['trace'])} errors={len(errors)}")
    for name, check in disagreements:
        print(f"  symtable disagreement {name}: {check}")
    for name, error in errors:
        print(f"  trace error {name}: {error}")
    return 0


if __name__ == "__main__":
    assert len(sys.argv) == 4, __doc__
    sys.exit(main(*sys.argv[1:]))
