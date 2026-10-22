"""`manage graph wiki`: the codebase wiki of the selected checkout's registered graph, checked or regenerated under
docs/codebase_wiki/ of the project's data root (graph/knowledge/wiki.py). The store is read as `manage graph search` reads
it and refused the same way, and the answer gives the graph's freshness beside the pages. The command areas a page names
come from the AREA_HANDLERS table of each family service in the checkout, read from its source so no family imports
another, each handler the graph node of its function, linked to the area's command page in the active language's
reference."""
import ast
from pathlib import Path

from kaizen_components.denials import KaizenDenied
from kaizen_components.graph.knowledge import reads, store, wiki
from kaizen_components.language_text import command, flag, word
from kaizen_components.savmi.catalogue import surface_flag
from kaizen_components.savmi.contract import FAMILIES


def bindings(path, tree):
    """The graph node each top-level function and each absolute from-import of a module binds, by the name it binds."""
    bound = {node.name: f"{path}::{node.name}" for node in tree.body if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))}
    for node in tree.body:
        if isinstance(node, ast.ImportFrom) and node.module and not node.level:
            for alias in node.names:
                bound[alias.asname or alias.name] = node.module.replace(".", "/") + f".py::{alias.name}"
    return bound


def areas(root):
    """Every command area whose AREA_HANDLERS entry in the checkout's family service names a function the service
    defines or imports: its command, its command page from the data root, and its handler's graph node id. A checkout
    without the services has none."""
    from kaizen_components.manage.command_doc import page_path, reference_directory

    found = []
    for family in FAMILIES:
        path = f"kaizen_components/{family}/service.py"
        try:
            tree = ast.parse((Path(root) / path).read_bytes())
        except (OSError, SyntaxError, ValueError):
            continue
        table = next((node.value for node in tree.body if isinstance(node, ast.Assign)
                      and any(isinstance(target, ast.Name) and target.id == "AREA_HANDLERS" for target in node.targets)), None)
        if not isinstance(table, ast.Dict):
            continue
        bound = bindings(path, tree)
        for key, value in zip(table.keys, table.values):
            if isinstance(key, ast.Constant) and isinstance(key.value, str) and isinstance(value, ast.Name) and value.id in bound:
                found.append({"label": f"kaizen.py {command(family, key.value)}", "handler": bound[value.id],
                              "page": f"{reference_directory()}/{page_path(family, key.value)}"})
    return found


def execute(leaf, options, settings, selected):
    """Help with no action, a refusal of both, else the pages written or checked against the registered graph."""
    actions = [name for name in ("--regenerate", "--check") if options.get(name)]
    if len(actions) > 1:
        raise KaizenDenied("DENIED_ARGUMENT_CONFLICT", {
            "flags": [surface_flag(name) for name in actions],
            "required_action": word("reference.required_action", regenerate=surface_flag("--regenerate"), check=surface_flag("--check")),
        }, exit_code=2)
    if not actions:
        from kaizen_components.savmi.help_text import render_leaf

        return {"status": "OK", "message": render_leaf(leaf.family, leaf.area, leaf.verb)}
    from kaizen_components.manage.graph_service import located
    from kaizen_components.paths import DATA_ROOT

    conn, location = located(leaf, selected)
    try:
        rendered = wiki.pages(conn, areas(selected.root), f"kaizen.py {command('manage', 'graph', 'wiki')} {flag('--regenerate')}")
        facts = store.build_facts(conn)
    finally:
        conn.close()
    result = wiki.write(DATA_ROOT, rendered) if actions[0] == "--regenerate" else wiki.report(DATA_ROOT, rendered)
    return {"status": "OK", "project": selected.facts(), "store": location, "wiki": result, "drift": result["drift"],
            "freshness": reads.freshness(selected.root, facts, settings.get("source_policy"))}
