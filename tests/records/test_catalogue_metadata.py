"""Catalogue metadata checks: every formatted consumer matches its declared fields and every English key has one owner."""

from __future__ import annotations

import ast
from collections import defaultdict
from pathlib import Path
from string import Formatter
import unittest

from kaizen_components.language_pack_data import read_topic
from kaizen_components.reprose_engine.campaign import campaign_language
from kaizen_components.reprose_engine.conformance import texts as conformance
from kaizen_components.savmi import catalogue, contract
from kaizen_components.savmi.catalogue import validation


def _enclosing(node, parents):
    while node in parents:
        node = parents[node]
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            return node.name
    return "<module>"


def _campaign_factory_shape(tree, declarations, owner, unresolved):
    """Admit only the explicit immutable campaign recipe and canonical token snapshots."""
    def shape(expression):
        return ast.dump(ast.parse(expression, mode='eval').body)
    expected = {
        shape('Message(word_key, (), canonical_word)'),
        shape('Message(label_key, (), label.canonical)'),
        shape('Message(key, tuple(captured.items()), canonical)'),
    }
    actual = [ast.dump(node) for node in ast.walk(tree)
              if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == 'Message']
    snapshots = {target.id: ast.dump(node.value) for node in ast.walk(tree) if isinstance(node, ast.Assign)
                 for target in node.targets if isinstance(target, ast.Name) and target.id in {'captured', 'canonical'}}
    required = {
        'captured': shape('{name: capture(value) for name, value in values.items()}'),
        'canonical': shape('template.format(**{name: value.canonical for name, value in captured.items()})'),
    }
    words = declarations.get('CANONICAL_WORDS')
    runtime = declarations['RUNTIME_WORDS']
    keys = {key for fields in runtime.values() for key in fields.values()}
    if len(actual) != 3 or set(actual) != expected or snapshots != required:
        unresolved.append((owner, 'unrecognized campaign metadata construction'))
    if not isinstance(words, dict) or set(words) != keys or any(
            value != catalogue.ENGLISH_PACK.get(key) for key, value in (words or {}).items()):
        unresolved.append((owner, 'invalid canonical campaign runtime words'))
    for fields in declarations['DISPLAY_LABELS'].values():
        for choices in fields.values():
            if any(label != catalogue.ENGLISH_PACK.get(key) for label, key in choices.items()):
                unresolved.append((owner, 'invalid canonical campaign label'))


def _campaign_message_consumers(sources, register, unresolved):
    """Resolve only declared campaign exception factories and their exact captures."""
    base = "reprose_engine/campaign/"
    owner = base + "message_display.py"
    tree = sources[owner]
    declarations = {target.id: ast.literal_eval(node.value)
                    for node in tree.body if isinstance(node, ast.Assign)
                    for target in node.targets if isinstance(target, ast.Name)
                    and target.id in {"MESSAGES", "RUNTIME_WORDS", "DISPLAY_LABELS", "CANONICAL_WORDS"}}
    messages, runtime, labels = (declarations[name] for name in ("MESSAGES", "RUNTIME_WORDS", "DISPLAY_LABELS"))
    _campaign_factory_shape(tree, declarations, owner, unresolved)
    state_tree = sources[base + "reprocessing.py"]
    maps = [ast.literal_eval(node.value) for node in state_tree.body if isinstance(node, ast.Assign)
            and any(isinstance(target, ast.Name) and target.id == "MESSAGE_KEYS" for target in node.targets)]
    if len(maps) != 1 or not set(runtime) <= set(messages) or not set(labels) <= set(messages):
        unresolved.append((owner, "undeclared campaign display map"))
        return
    message_keys = maps[0]
    if not set(message_keys.values()) <= set(messages):
        unresolved.append((owner, "unknown campaign reprocessing key"))
    used = set()
    dynamic = []
    for filename in ("submission.py", "reprocessing.py"):
        relative = base + filename
        current = sources[relative]
        parents = {child: node for node in ast.walk(current) for child in ast.iter_child_nodes(node)}
        for call in (node for node in ast.walk(current) if isinstance(node, ast.Call)):
            function = ast.unparse(call.func)
            direct = function == "display_exception"
            mapped = filename == "reprocessing.py" and function == "failure"
            if not direct and not mapped:
                continue
            reference = f"{relative}:{call.lineno}"
            if direct and filename == "reprocessing.py" and _enclosing(call, parents) == "failure":
                if (len(call.args) != 2 or ast.unparse(call.args[1]) != "MESSAGE_KEYS[key]"
                        or [(kw.arg, ast.unparse(kw.value)) for kw in call.keywords]
                        != [("_canonical_template", "text_source.TEXT[key]"), (None, "values")]):
                    unresolved.append((reference, "unrecognized campaign factory"))
                dynamic.append(reference)
                continue
            position = 1 if direct else 0
            argument = call.args[position] if len(call.args) == position + 1 else None
            if not isinstance(argument, ast.Constant):
                unresolved.append((reference, "dynamic campaign exception key"))
                continue
            key = argument.value
            if mapped:
                key = message_keys.get(key)
            supplied = {kw.arg for kw in call.keywords}
            if key not in messages or None in supplied or supplied != set(messages[key][1]):
                unresolved.append((reference, "invalid campaign key or captures", key, sorted(supplied, key=str)))
                continue
            used.add(key)
            fields = supplied | set(runtime.get(key, {}))
            for word_key in runtime.get(key, {}).values():
                if word_key not in catalogue.ENGLISH_PACK:
                    unresolved.append((reference, "unknown campaign runtime word", word_key))
            for field, choices in labels.get(key, {}).items():
                if field not in supplied or not set(choices.values()) <= set(catalogue.ENGLISH_PACK):
                    unresolved.append((reference, "unknown campaign display label", field))
            if fields:
                register((key,), fields, reference)
    if len(dynamic) != 1 or used != set(messages):
        unresolved.append((owner, "campaign declaration/consumer mismatch", sorted(set(messages) - used)))


def _shared_message_consumers(sources, register, unresolved):
    """Resolve explicit source-owned message calls, never guessed keys or capture names."""
    for relative, tree in sources.items():
        if relative == "reprose_engine/campaign/message_display.py":
            _campaign_message_consumers(sources, register, unresolved)
        if relative == "message_display.py":
            continue
        direct, modules = {}, set()
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module == "kaizen_components.message_display":
                direct.update({alias.asname or alias.name: alias.name for alias in node.names
                               if alias.name in {"text", "exception"}})
            elif isinstance(node, ast.ImportFrom) and node.module == "kaizen_components":
                modules.update(alias.asname or alias.name for alias in node.names if alias.name == "message_display")
            elif isinstance(node, ast.Import):
                modules.update(alias.asname or alias.name for alias in node.names
                               if alias.name == "kaizen_components.message_display")
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            kind = direct.get(node.func.id) if isinstance(node.func, ast.Name) else None
            if (isinstance(node.func, ast.Attribute) and ast.unparse(node.func.value) in modules
                    and node.func.attr in {"text", "exception"}):
                kind = node.func.attr
            if kind is None:
                continue
            position = 1 if kind == "exception" else 0
            reference = f"{relative}:{node.lineno}"
            argument = node.args[position] if len(node.args) == position + 1 else None
            if (not isinstance(argument, ast.Constant) or not isinstance(argument.value, str)
                    or any(item.arg is None for item in node.keywords)):
                unresolved.append((reference, "dynamic owned-message key or captures"))
                continue
            register((argument.value,), {item.arg for item in node.keywords}, reference)


def _formatted_inventory(root):
    """Audit direct and module-qualified consumers; dynamic branches require explicit resolution."""
    sources = {}
    for path in sorted(root.rglob("*.py")):
        relative = path.relative_to(root).as_posix()
        if "/languages/" not in relative:
            sources[relative] = ast.parse(path.read_text(encoding="utf-8-sig"), filename=str(path))
    for name in ("declare_model_roots.py", "provision-test-fixtures.py", "installer_language.py"):
        external = root.parent / "setup" / name
        sources["../setup/" + name] = ast.parse(external.read_text(encoding="utf-8-sig"), filename=str(external))
    flag_fields = {"flag_" + key[5:].replace("-", "_") for key in catalogue.ENGLISH_PACK
                   if key.startswith("flag.") and key.count(".") == 1}
    selector_fields = {"family", "area", "verb"}
    consumers = defaultdict(list)
    unresolved = []

    def fields(call, relative, function):
        supplied = {keyword.arg for keyword in call.keywords if keyword.arg is not None}
        pending = []
        for keyword in call.keywords:
            if keyword.arg is not None:
                continue
            expression = ast.unparse(keyword.value)
            if expression == "flag_words()":
                supplied |= flag_fields
            elif expression == "_selector_words(leaf)":
                supplied |= selector_fields
            elif expression == "shown" and relative == "manage/engine_service.py":
                supplied |= {"identifier", "name", "folder", "work"}
            elif expression == "surfaces" and relative == "reprose_engine/campaign/campaign_language.py":
                supplied |= set(campaign_language.CONFORMANCE)
            elif expression == "names" and function in {"render_area", "_area_page", "render_leaf", "_verb_page"}:
                supplied |= {"family", "area"} if function in {"render_area", "_area_page"} else selector_fields
            else:
                pending.append(expression)
        return supplied, pending

    def register(keys, supplied, reference):
        for key in keys:
            consumers[key].append((supplied, reference))

    for relative, tree in sources.items():
        parents = {child: node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}
        imported, modules = set(), set()
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                if node.module.endswith(("catalogue", "language_text")):
                    imported |= {alias.asname or alias.name for alias in node.names
                                 if alias.name in {"word", "fallback_word", "boundary_word"}}
                if node.module.endswith("savmi"):
                    modules |= {alias.asname or alias.name for alias in node.names if alias.name == "catalogue"}
            if isinstance(node, ast.Import):
                modules |= {alias.asname or alias.name for alias in node.names
                            if alias.name.endswith("savmi.catalogue")}
        if relative == "savmi/catalogue/__init__.py":
            imported |= {"word", "fallback_word"}
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            direct = isinstance(node.func, ast.Name) and node.func.id in imported
            qualified = (isinstance(node.func, ast.Attribute) and node.func.attr in {"word", "fallback_word"}
                         and ast.unparse(node.func.value) in modules)
            if not (direct or qualified) or not node.keywords:
                continue
            reference = f"{relative}:{node.lineno}"
            if not node.args:
                unresolved.append((reference, "missing positional catalogue key"))
                continue
            function = _enclosing(node, parents)
            expression = ast.unparse(node.args[0])
            supplied, pending = fields(node, relative, function)
            if isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str) and not pending:
                register((node.args[0].value,), supplied, reference)
            elif (not pending and (relative, expression) in {
                    ("scope/task_order_records.py", "_NAME_MOVED_TASKS"),
                    ("scope/program_authoring.py", "_LIST_EVERY_MEMBER"),
                    ("goal_records.py", "_LIST_WORK")}):
                values = [statement.value for statement in tree.body if isinstance(statement, ast.Assign)
                          and any(isinstance(target, ast.Name) and target.id == expression
                                  for target in statement.targets)]
                if len(values) == 1 and isinstance(values[0], ast.Constant) and isinstance(values[0].value, str):
                    register((values[0].value,), supplied, reference)
                else:
                    unresolved.append((reference, "nonliteral planning message constant", expression))
            elif (relative == "message_display.py" and function == "render" and expression == "message.key"
                  and pending == ["values"] and not supplied):
                _shared_message_consumers(sources, register, unresolved)
            elif relative == "savmi/catalogue/__init__.py" and function == "fallback_word" and expression == "key":
                if pending != ["values"] or supplied:
                    unresolved.append((reference, expression, pending))
            elif relative == "language_text.py" and function in {"word", "boundary_word"} and expression == "key":
                if pending != ["values"] or supplied or ast.unparse(node.func) != "fallback_word":
                    unresolved.append((reference, expression, pending))
            elif (relative == "delegation_text.py" and function == "message" and expression == "MESSAGES[key]"
                  and pending == ["arguments"] and not supplied):
                declarations = {target.id: ast.literal_eval(statement.value)
                                for statement in tree.body if isinstance(statement, ast.Assign)
                                for target in statement.targets if isinstance(target, ast.Name)
                                and target.id in {"MESSAGES", "_MESSAGE_ARGUMENTS"}}
                messages = declarations["MESSAGES"]
                arguments = declarations["_MESSAGE_ARGUMENTS"]
                if not set(arguments) <= set(messages):
                    unresolved.append((reference, "unknown dynamic remedy argument key"))
                for key, values in arguments.items():
                    register((messages[key],), set(values), reference)
                for key in messages.keys() - arguments.keys():
                    if any(field is not None for _, field, _, _ in Formatter().parse(catalogue.ENGLISH_PACK[messages[key]])):
                        unresolved.append((reference, "undeclared remedy arguments", key))
            elif (relative == "verify/delegation_check_text.py" and function == "_remedy"
                  and expression == "key" and pending == ["arguments"] and not supplied):
                declarations = {target.id: ast.literal_eval(statement.value)
                                for statement in tree.body if isinstance(statement, ast.Assign)
                                for target in statement.targets if isinstance(target, ast.Name)
                                and target.id in {"MESSAGES", "FINDINGS", "_MESSAGE_ARGUMENTS"}}
                keys = set(declarations["MESSAGES"].values())
                keys |= {value[1] for value in declarations["FINDINGS"].values()}
                arguments = declarations["_MESSAGE_ARGUMENTS"]
                if not set(arguments) <= keys:
                    unresolved.append((reference, "unknown dynamic check-remedy argument key"))
                for key, values in arguments.items():
                    register((key,), set(values), reference)
                for key in keys - arguments.keys():
                    if any(field is not None for _, field, _, _ in Formatter().parse(catalogue.ENGLISH_PACK[key])):
                        unresolved.append((reference, "undeclared check-remedy arguments", key))
            elif (relative == "manage/gui_service.py" and function == "_interface_remedy"
                  and expression == "key" and not pending and supplied == {"flag_campaign_root"}):
                parent = parents.get(node)
                guard = parents.get(parent) if parent is not None else None
                expected = "key == 'runtime.manage.adapters.gui.campaign_root'"
                if isinstance(guard, ast.If) and ast.unparse(guard.test) == expected:
                    register(("runtime.manage.adapters.gui.campaign_root",), supplied, reference)
                else:
                    unresolved.append((reference, "unrecognized GUI remedy guard"))
            elif (relative == "savmi/catalogue/__init__.py"
                  and expression in {"leaf.effect", "leaf.example", "leaf.remedy"}):
                if pending:
                    unresolved.append((reference, expression, pending))
                else:
                    attribute = expression.split(".")[1]
                    register({getattr(leaf, attribute) for leaf in contract.LEAVES.values()}, supplied, reference)
            elif relative == "manage/command_doc.py" and expression == "route" and not pending:
                register(("doc.page.prerequisites", "doc.page.area_route"), supplied, reference)
            elif (relative == "scope/unanswered_questions.py" and function == "_deny"
                  and expression in {"key", "key.replace('deny.', 'error.', 1)"}
                  and pending == ["values"] and not supplied):
                pass
            elif (relative == "manage/command_doc.py" and function == "_deny"
                  and expression in {"f'reference.error.{kind}'", "f'reference.action.{kind}'"}
                  and pending == ["values"] and not supplied):
                pass
            else:
                unresolved.append((reference, expression, pending))

    for relative in ("scope/unanswered_questions.py", "manage/command_doc.py"):
        tree = sources[relative]
        parents = {child: node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Name):
                continue
            function = _enclosing(node, parents)
            reference = f"{relative}:{node.lineno}"
            if relative == "scope/unanswered_questions.py" and node.func.id in {"_deny", "_selection_denial"}:
                if len(node.args) < 2 or not isinstance(node.args[1], ast.Constant):
                    if function != "_selection_denial":
                        unresolved.append((reference, ast.unparse(node)))
                    continue
                key = node.args[1].value
                supplied, pending = fields(node, relative, function)
                if pending or not isinstance(key, str) or not key.startswith("deny."):
                    unresolved.append((reference, ast.unparse(node)))
                    continue
                supplied |= flag_fields
                if node.func.id == "_selection_denial":
                    supplied |= {"field", "example"}
                register((key, key.replace("deny.", "error.", 1)), supplied, reference)
            elif relative == "manage/command_doc.py" and node.func.id == "_deny":
                if len(node.args) != 3 or not isinstance(node.args[0], ast.Constant):
                    unresolved.append((reference, ast.unparse(node)))
                    continue
                kind = node.args[0].value
                supplied, pending = fields(node, relative, function)
                if pending or kind not in {"language", "path", "collision"}:
                    unresolved.append((reference, ast.unparse(node)))
                    continue
                register(("reference.error." + kind, "reference.action." + kind),
                         supplied | {"language", "path"}, reference)
    return consumers, unresolved


class CatalogueMetadataChecks(unittest.TestCase):
    def test_formatted_consumers_match_positive_metadata_and_supply_reference_fields(self):
        root = Path(catalogue.__file__).resolve().parents[2]
        consumers, unresolved = _formatted_inventory(root)
        self.assertEqual(unresolved, [], "Resolve each new dynamic formatted consumer explicitly")
        derived = {getattr(leaf, attribute) for leaf in contract.LEAVES.values()
                   for attribute in ("effect", "example", "remedy")}
        self.assertEqual(set(consumers) - derived, validation.EXPLICIT_FORMAT_KEYS)
        self.assertEqual(set(consumers), validation.formatted_keys(contract.LEAVES))
        for key, calls in consumers.items():
            self.assertIn(key, catalogue.ENGLISH_PACK, key)
            required = {field for _, field, _, _ in Formatter().parse(catalogue.ENGLISH_PACK[key]) if field is not None}
            for supplied, reference in calls:
                self.assertFalse(required - supplied, (key, reference, sorted(required - supplied)))

    def test_english_keys_retain_component_module_source_ownership(self):
        root = Path(catalogue.__file__).resolve().parents[3]
        owners = defaultdict(list)
        for owner in catalogue.OWNERS:
            folder = root.joinpath(*owner.split("."), "languages", "english")
            for path in sorted(folder.glob("*.py")):
                if path.stem == "__init__" or (owner, path.stem) == (conformance.OWNER, conformance.topic("english")):
                    continue
                tree = ast.parse(path.read_text(encoding="utf-8-sig"), filename=str(path))
                words = read_topic(owner, "english", path.stem)
                if words:
                    declarations = [node for node in ast.walk(tree) if isinstance(node, (ast.Assign, ast.AnnAssign))]
                    self.assertTrue(declarations, str(path))
                for key in words:
                    owners[key].append(path.relative_to(root).as_posix())
        self.assertEqual(set(owners), set(catalogue.ENGLISH_PACK))
        self.assertEqual({key: paths for key, paths in owners.items() if len(paths) != 1}, {})


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "pure",
    "subjects": ["kaizen_components.savmi.catalogue.validation", "kaizen_components.savmi.catalogue"],
}
