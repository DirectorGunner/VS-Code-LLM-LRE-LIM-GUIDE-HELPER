"""Closed-value localization preserves domain authority and free-form user data."""
import copy
import unittest
from unittest.mock import patch

from kaizen_components.denials import KaizenDenied
from kaizen_components.language_pack_data import read_topic
from kaizen_components.savmi import catalogue, help_text
from kaizen_components.savmi.choice_contract import (
    DOMAINS, LIST_ONLY_VALUE_FIELDS, OPTION_CHOICES, PAYLOAD_CHOICES, PROMPT_CHOICES,
)
from kaizen_components.savmi.choice_translation import normalize_values, translated
from kaizen_components.savmi.contract import LEAVES, UNDER_DEVELOPMENT_NOUNS, _SURFACE
from kaizen_components.savmi.input_translation import normalize_payload
from kaizen_components.savmi.leaf_inputs import LEAF_INPUTS
from kaizen_components.savmi.request import _payload, prepare_options
SPANISH = read_topic('kaizen_components.savmi', 'spanish', 'spanish_choices')


class LanguageChoiceChecks(unittest.TestCase):
    def setUp(self):
        catalogue.forget()
        self.addCleanup(catalogue.forget)
        self.enterContext(patch.object(catalogue, "pack_name", return_value="english"))

        def load(owner, language):
            name = f"{owner}.languages.{language}"
            if name == "kaizen_components.savmi.languages.fixture":
                return (SPANISH, {"field.executor": "ejecutor", "field.decision": "decisión",
                                                      "field.answered_by": "respondido_por"})
            raise ModuleNotFoundError(name=name)

        with patch.object(catalogue, "load_parts", side_effect=load):
            self.enterContext(catalogue.using_language("fixture"))

    def test_declared_values_match_the_validating_owner_vocabularies(self):
        from kaizen_components.plan_task_support import _EXECUTORS
        from kaizen_components.scope.plan_qa_records import _ANSWERED_BY
        from kaizen_components.session_records_support import PERMISSION_MODES
        from kaizen_components.schemas.registry import EVAL_VERDICTS, KAIZEN_ENUMS
        from kaizen_components.manage.content_store_records import CONTENT_STORE_ROLES, CONTENT_STORE_SCOPES, PUBLICATION_POSTURES
        from kaizen_components.manage.record_purge_tables import PURGE_ACTIONS
        from kaizen_components.manage.reports import REPORT_MAP
        from kaizen_components.graph.knowledge.reads import MODES
        from kaizen_components.doctrine.item_queries import STATES

        owners = {"executor": _EXECUTORS, "answered_by": _ANSWERED_BY, "permission_mode": PERMISSION_MODES,
                  "verdict": EVAL_VERDICTS, "report_kind": REPORT_MAP, "graph_mode": MODES,
                  "content_role": CONTENT_STORE_ROLES, "content_scope": CONTENT_STORE_SCOPES,
                  "publication_posture": PUBLICATION_POSTURES, "plan_action": PURGE_ACTIONS,
                  "publication_state": STATES}
        owners.update({name: KAIZEN_ENUMS[name] for name in
                       ("priority", "learning_category", "authority_tier", "node_role")})
        for domain, values in owners.items():
            self.assertEqual(set(DOMAINS[domain]), set(values), domain)

    def test_metadata_only_names_admitted_fields_and_flags(self):
        for key, domains in PAYLOAD_CHOICES.items():
            declaration = LEAF_INPUTS[key]
            names = {name for name, _ in (*declaration.required, *declaration.optional)}
            self.assertLessEqual(set(domains), names, key)
        for key, domains in OPTION_CHOICES.items():
            flags = (_SURFACE[key[0]][key[1]][key[2]].flags
                     if key[:2] in UNDER_DEVELOPMENT_NOUNS else LEAVES[key].flags)
            self.assertLessEqual(set(domains), set(flags), key)
        for domain in DOMAINS:
            self.assertTrue(domain in PROMPT_CHOICES.values() or any(
                domain in entry.values() for entry in [*PAYLOAD_CHOICES.values(), *OPTION_CHOICES.values()]))

    def test_every_choice_has_a_spanish_value_and_canonical_equivalent(self):
        expected = {f"choice.{domain}.{value}" for domain, values in DOMAINS.items() for value in values}
        self.assertEqual(set(SPANISH) - {"choice.allowed", "choice.required_action"}, expected)
        for domain, values in DOMAINS.items():
            for canonical, localized in zip(values, translated(domain)):
                self.assertEqual(catalogue.canonical("choice." + domain, localized, values), canonical)
                self.assertEqual(catalogue.canonical("choice." + domain, canonical, values), canonical)

    def test_all_declared_payload_choices_normalize_without_changing_extra_data(self):
        for key, fields in PAYLOAD_CHOICES.items():
            leaf = LEAVES[key]
            for field, domain in fields.items():
                for value, localized in zip(DOMAINS[domain], translated(domain)):
                    opaque = {"state": localized, "title": "no translation"}
                    list_only = (*key, field) in LIST_ONLY_VALUE_FIELDS
                    payload = {field: [localized] if list_only else localized, "opaque": opaque}
                    actual = normalize_values(leaf, payload)
                    self.assertEqual(actual[field], [value] if list_only else value, (key, field, localized))
                    self.assertIs(actual["opaque"], opaque)

    def test_all_declared_flags_normalize_to_the_same_options_as_canonical_input(self):
        for key, flags in OPTION_CHOICES.items():
            leaf = LEAVES[key]
            for flag, domain in flags.items():
                for value, localized in zip(DOMAINS[domain], translated(domain)):
                    authored = {flag: localized, "--query": localized}
                    actual = prepare_options(leaf, authored)
                    self.assertEqual(actual[flag], value)
                    self.assertEqual(actual["--query"], localized)
                    self.assertEqual(authored[flag], localized)

    def test_unknown_payload_choices_types_and_null_stay_with_domain_validator(self):
        leaf = LEAVES[("scope", "plan", "create")]
        for value in (None, True, 1, [], {"owner": "text"}, "unknown owner value"):
            payload = {"executor": copy.deepcopy(value)}
            self.assertEqual(normalize_values(leaf, payload), {"executor": value})
        self.assertEqual(normalize_values(leaf, {}), {})

    def test_unadmitted_lifecycle_values_and_search_filters_are_preserved(self):
        leaf = LEAVES[("adapt", "learning", "revise")]
        payload = {"status": "resuelto", "summary": "alta", "body": "propietario"}
        self.assertEqual(normalize_payload(leaf, payload), payload)
        options = prepare_options(LEAVES[("adapt", "learning", "search")], {"--status": "resuelto"})
        self.assertEqual(options["--status"], "resuelto")

    def test_set_accepts_translated_field_and_value_together(self):
        leaf = LEAVES[("scope", "plan", "create")]
        result = _payload(prepare_options(leaf, {"--set": ("ejecutor=propietario", "title=propietario")}))
        self.assertEqual(result, {"executor": "owner", "title": "propietario"})

    def test_answer_attribution_and_decision_reach_canonical_validator_values(self):
        result = normalize_payload(LEAVES[("scope", "answer", "create")],
                                   {"respondido_por": "conjunto", "decisión": "aprobado", "answer": "aprobado"})
        self.assertEqual(result, {"answered_by": "joint", "decision": "approved", "answer": "aprobado"})

    def test_unknown_closed_search_filter_names_flag_values_example_and_next_action(self):
        with self.assertRaises(KaizenDenied) as caught:
            prepare_options(LEAVES[("scope", "plan", "search")], {"--status": "inventado"})
        self.assertEqual(caught.exception.code, "DENIED_FLAG_VALUE_INVALID")
        self.assertEqual(caught.exception.fields["flag"], "--status")
        self.assertIn("listo", caught.exception.fields["allowed"])
        self.assertEqual(caught.exception.fields["example"], "--status listo")
        self.assertIn("--ayuda", caught.exception.fields["required_action"])

    def test_translated_plan_search_returns_the_existing_canonical_state(self):
        from kaizen_components.scope import service
        leaf = LEAVES[("scope", "plan", "search")]
        rows = [{"id": "p_ready", "state": "ready"}, {"id": "p_completed", "state": "completed"}]
        with patch("kaizen_components.plan_aggregate_records.list_plans",
                   return_value={"status": "OK", "records": rows}):
            result = service.execute(leaf, {"--status": "listo"})
        self.assertEqual(result["records"], rows[:1])
        self.assertEqual(result["filtered_from"], 2)

    def test_adapt_planning_searches_share_the_canonical_state_filters(self):
        from kaizen_components.adapt import service
        rows = [{"id": "p_ready", "state": "ready"}, {"id": "p_completed", "state": "completed"}]
        for area, owner in (("plan", "kaizen_components.plan_aggregate_records.list_plans"),
                            ("research", "kaizen_components.plan_aggregate_records.list_plans"),
                            ("program", "kaizen_components.program_records.list_programs"),
                            ("situation", "kaizen_components.adapt.situation_report.search_situations")):
            with self.subTest(area=area), patch(owner, return_value={"status": "OK", "records": rows}):
                result = service.execute(LEAVES[("adapt", area, "search")], {"--status": "listo"})
            self.assertEqual(result["records"], rows[:1])

    def test_translated_machine_scope_reaches_the_same_domain_adapter(self):
        from kaizen_components.manage import service
        leaf = LEAVES[("manage", "rules", "search")]
        with patch.dict(service.AREA_HANDLERS, rules=lambda leaf, verb, options: dict(options)):
            result = service.execute(leaf, {"--scope": "máquina", "--state": "publicado"})
        self.assertEqual(result, {"--scope": "machine", "--state": "published"})
        with self.assertRaises(KaizenDenied):
            prepare_options(LEAVES[("manage", "definitions", "search")], {"--scope": "máquina"})

    def test_help_uses_the_same_values_as_input_normalization(self):
        leaf = LEAVES[("scope", "plan", "create")]
        fields = help_text.field_rows(LEAF_INPUTS[("scope", "plan", "create")].optional, leaf)
        text = dict(fields)["ejecutor"]
        for value in translated("executor"):
            self.assertIn(value, text)
        flag = help_text.flag_help(LEAVES[("scope", "plan", "search")], "--status")
        for value in translated("plan_state"):
            self.assertIn(value, flag)

    def test_skill_action_domains_match_the_public_validating_owners(self):
        import ast
        from pathlib import Path
        from kaizen_components.manage import skill_dispatch
        from kaizen_components.skill_context_management import sync

        tree = ast.parse(Path(skill_dispatch.__file__).read_text(encoding="utf-8"))
        for verb in ("register", "rebuild"):
            branches = [node for node in ast.walk(tree) if isinstance(node, ast.If)
                        and isinstance(node.test, ast.Compare) and ast.unparse(node.test) == f"verb == '{verb}'"]
            self.assertEqual(len(branches), 1, verb)
            admitted = {node.comparators[0].value for node in ast.walk(branches[0])
                        if isinstance(node, ast.Compare) and isinstance(node.left, ast.Name) and node.left.id == "action"
                        and len(node.ops) == 1 and isinstance(node.ops[0], ast.Eq)
                        and isinstance(node.comparators[0], ast.Constant)}
            domain = PAYLOAD_CHOICES[("manage", "skills", verb)]["action"]
            self.assertEqual(set(DOMAINS[domain]), admitted)
        tree = ast.parse(Path(sync.__file__).read_text(encoding="utf-8"))
        guards = [node for node in ast.walk(tree) if isinstance(node, ast.Compare)
                  and isinstance(node.left, ast.Name) and node.left.id == "action"
                  and len(node.ops) == 1 and isinstance(node.ops[0], ast.NotIn)]
        self.assertEqual(len(guards), 1)
        domain = PAYLOAD_CHOICES[("manage", "skills", "reconcile")]["action"]
        self.assertEqual(set(DOMAINS[domain]), ast.literal_eval(guards[0].comparators[0]))
        self.assertNotIn(("manage", "skills", "search"), PAYLOAD_CHOICES)
        self.assertNotIn("--input_json", LEAVES[("manage", "skills", "search")].flags)

    def test_skill_json_action_aliases_reach_canonical_service_namespaces(self):
        from kaizen_components import paths, planning_support, skill_context
        from kaizen_components.manage import service, skill_dispatch

        opaque = {"store_root": "work/owner-{ñ}", "host": ["codex", "claude"], "confirm_plan": "a" * 64}
        with catalogue.using_language("spanish"):
            for verb in ("register", "rebuild", "reconcile"):
                leaf = LEAVES[("manage", "skills", verb)]
                domain = PAYLOAD_CHOICES[("manage", "skills", verb)]["action"]
                for canonical, localized in zip(DOMAINS[domain], translated(domain)):
                    for field in ("action", "acción"):
                        for value in (canonical, localized):
                            payload = {field: value, **copy.deepcopy(opaque)}
                            if verb != "reconcile":
                                payload["skill"] = ["owner-{ñ}", "planificar"]
                            original = copy.deepcopy(payload)
                            with self.subTest(verb=verb, field=field, value=value), \
                                    patch.object(planning_support, "load_payload", return_value=payload), \
                                    patch.object(paths, "declared_path_value", side_effect=lambda value, **_: value), \
                                    patch.object(skill_dispatch, "_skill_management_dispatch", side_effect=lambda _, args: vars(args)) as dispatch, \
                                    patch.object(skill_context, "context_sync", side_effect=vars) as sync:
                                result = service.execute(leaf, {"--input_json": "work/not-opened.json"})
                            self.assertEqual(result["action"], canonical)
                            for name, supplied in opaque.items():
                                self.assertEqual(result[name], supplied)
                            self.assertEqual(result["skill"], original.get("skill"))
                            self.assertEqual(payload, original)
                            self.assertEqual(dispatch.call_count, int(verb != "reconcile"))
                            self.assertEqual(sync.call_count, int(verb == "reconcile"))
                for options in ({}, {"--input_json": "work/not-opened.json"}):
                    with patch.object(planning_support, "load_payload", return_value={}), \
                            patch.object(skill_dispatch, "_skill_management_dispatch", side_effect=lambda _, args: vars(args)), \
                            patch.object(skill_context, "context_sync", side_effect=vars):
                        result = service.execute(leaf, options)
                    self.assertEqual(result["action"], "plan")
                rows = dict(help_text.field_rows(LEAF_INPUTS[("manage", "skills", verb)].optional, leaf))
                for value in translated(domain):
                    self.assertIn(value, rows["acción"])
                self.assertIn("planificar", rows["acción"])

    def test_skill_translated_apply_still_requires_confirmation_before_effects(self):
        from contextlib import ExitStack
        from pathlib import Path
        from kaizen_components import planning_support, skill_context, skill_management
        from kaizen_components.manage import service, skill_dispatch

        with ExitStack() as stack:
            stack.enter_context(catalogue.using_language("spanish"))
            stack.enter_context(patch.object(skill_dispatch, "_skill_store_root", return_value=Path("work")))
            mutations = [stack.enter_context(patch.object(skill_management, name))
                         for name in ("apply_link_plan", "apply_store_index_plan")]
            context = stack.enter_context(patch.object(skill_context, "context_sync"))
            for verb in ("register", "rebuild", "reconcile"):
                for confirmation in (None, "", "owner-invalid-hash"):
                    payload = {"acción": "aplicar", "confirmar_plan": confirmation}
                    with self.subTest(verb=verb, confirmation=confirmation), \
                            patch.object(planning_support, "load_payload", return_value=payload):
                        with self.assertRaises(KaizenDenied) as caught:
                            service.execute(LEAVES[("manage", "skills", verb)], {"--input_json": "work/not-opened.json"})
                    self.assertEqual(caught.exception.code, "DENIED_SKILL_CONFIRM_PLAN_REQUIRED")
            for mutation in (*mutations, context):
                mutation.assert_not_called()

    def test_skill_unknown_values_and_types_keep_existing_owner_refusals(self):
        from contextlib import ExitStack
        from pathlib import Path
        from kaizen_components import planning_support, skill_management
        from kaizen_components.manage import service, skill_dispatch
        from kaizen_components.skill_context_management import sync

        with ExitStack() as stack:
            stack.enter_context(catalogue.using_language("spanish"))
            stack.enter_context(patch.object(skill_dispatch, "_skill_store_root", return_value=Path("work")))
            effects = [stack.enter_context(patch.object(skill_management, name)) for name in
                       ("apply_link_plan", "apply_store_index_plan", "build_link_plan", "build_store_index_plan",
                        "index_status", "link_status")]
            effects += [stack.enter_context(patch.object(sync, "_plan")), stack.enter_context(patch.object(sync, "write_tx"))]
            for verb in ("register", "rebuild", "reconcile"):
                leaf = LEAVES[("manage", "skills", verb)]
                for value in ("owner-{ñ}", True, 7, ["plan"], {"opaque": "apply"}):
                    payload = {"acción": copy.deepcopy(value)}
                    self.assertEqual(normalize_payload(leaf, payload), {"action": value})
                    with self.subTest(verb=verb, value=value), \
                            patch.object(planning_support, "load_payload", return_value=payload):
                        with self.assertRaises(KaizenDenied) as caught:
                            service.execute(leaf, {"--input_json": "work/not-opened.json"})
                    expected = "DENIED_SKILL_CONTEXT_ACTION_INVALID" if verb == "reconcile" else "DENIED_USAGE"
                    self.assertEqual(caught.exception.code, expected)
            for effect in effects:
                effect.assert_not_called()

    def test_additional_closed_domains_match_source_owner_declarations(self):
        import ast
        from pathlib import Path

        root = Path(__file__).resolve().parents[2]

        def constants(path):
            values = {}
            for node in ast.parse((root / path).read_text(encoding="utf-8")).body:
                if isinstance(node, (ast.Assign, ast.AnnAssign)):
                    targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                    if node.value is None:
                        continue
                    try:
                        value = ast.literal_eval(node.value)
                    except (ValueError, TypeError):
                        continue
                    for target in targets:
                        if isinstance(target, ast.Name):
                            values[target.id] = value
            return values

        provider = constants("kaizen_components/session_import/session_reads.py")
        session = constants("kaizen_components/session_record_store/session_reads.py")
        lifecycle = constants("kaizen_components/glld_records.py")["REVISION_STATUSES"]
        expected = {"provider_session_state": provider["SESSION_STATES"],
                    "kaizen_session_state": session["SESSION_STATES"],
                    "session_settable_state": session["SETTABLE_STATES"],
                    "session_rating": (*session["RATINGS"], session["CLEAR_RATING"]),
                    "learning_revision_status": lifecycle["learning"],
                    "gotcha_revision_status": lifecycle["gotcha"]}
        for domain, values in expected.items():
            self.assertEqual(set(DOMAINS[domain]), set(values), domain)
        for domain, path, function in (
            ("model_action", "kaizen_components/model_catalog_reconcile.py", "reconcile_catalog"),
            ("fleet_action", "kaizen_components/fleet/records.py", "reconcile"),
        ):
            tree = ast.parse((root / path).read_text(encoding="utf-8"))
            owner = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == function)
            guards = [node for node in ast.walk(owner) if isinstance(node, ast.Compare)
                      and isinstance(node.left, ast.Name) and node.left.id == "action"
                      and len(node.ops) == 1 and isinstance(node.ops[0], ast.NotIn)]
            self.assertEqual(len(guards), 1, domain)
            self.assertEqual(set(DOMAINS[domain]), set(ast.literal_eval(guards[0].comparators[0])))
        from kaizen_components.annotation_records import ANNOTATION_TARGETS
        from kaizen_components.schemas.registry import KAIZEN_ENUMS
        from kaizen_components.skill_management.core import HOST_SURFACES
        self.assertEqual(set(DOMAINS["annotation_target"]), set(ANNOTATION_TARGETS))
        self.assertEqual(set(DOMAINS["backend_lane"]), set(KAIZEN_ENUMS["backend_lane"]))
        self.assertEqual(set(DOMAINS["skill_host"]), set(HOST_SURFACES) | {"both"})

    def test_declared_list_choices_preserve_order_invalid_values_and_opaque_data(self):
        leaf = LEAVES[("manage", "model", "register")]
        opaque = {"lanes": ["texto"]}
        unknown = {"text": "texto"}
        authored = ["texto", "embed", unknown, None, "not-a-lane", "evaluar"]
        result = normalize_values(leaf, {"lanes": authored, "opaque": opaque})
        self.assertEqual(result["lanes"], ["text", "embed", unknown, None, "not-a-lane", "judge"])
        self.assertEqual(authored[0], "texto")
        self.assertIs(result["lanes"][2], unknown)
        self.assertIs(result["opaque"], opaque)
        for invalid in ("texto", None, True, 1, ("texto",)):
            self.assertEqual(normalize_values(leaf, {"lanes": invalid}), {"lanes": invalid})
        for verb in ("register", "rebuild", "reconcile"):
            leaf = LEAVES[("manage", "skills", verb)]
            self.assertEqual(normalize_values(leaf, {"host": ["ambos", "codex"]}), {"host": ["both", "codex"]})
        self.assertEqual(normalize_values(LEAVES[("manage", "skills", "reconcile")], {"host": "ambos"}), {"host": "both"})
        self.assertEqual(normalize_values(LEAVES[("manage", "skills", "register")], {"host": "ambos"}), {"host": "ambos"})
        other = LEAVES[("scope", "plan", "create")]
        self.assertEqual(normalize_values(other, {"lanes": ["texto"]}), {"lanes": ["texto"]})

    def test_spanish_revision_states_reach_only_their_validating_domains(self):
        learning = LEAVES[("adapt", "learning", "revise")]
        gotcha = LEAVES[("manage", "gotcha", "revise")]
        self.assertEqual(normalize_values(learning, {"status": "sustituido"}), {"status": "superseded"})
        self.assertEqual(normalize_values(gotcha, {"status": "resuelto"}), {"status": "resolved"})
        self.assertEqual(normalize_values(learning, {"status": "resuelto"}), {"status": "resuelto"})

    def test_spanish_examples_and_campaign_references_use_admitted_words(self):
        with catalogue.using_language("spanish"):
            graph = catalogue.example_text(LEAVES[("manage", "graph", "search")])
            self.assertIn("--modo impacto", graph)
            profile = help_text.render_leaf("manage", "profile", "create")
            self.assertIn("establecer: planificar|preguntar|agente|completo", profile)
            self.assertNotIn("set: plan|ask|agent|full", profile)
            resume = catalogue.word("doc.engine.configuration.resume")
            replay = catalogue.word("doc.engine.reprocessing.preview")
            evidence = catalogue.word("doc.engine.reprocessing.evidence")
            self.assertIn("archivo apartado", resume)
            self.assertIn("reprocesar --ruta-relativa", resume)
            self.assertIn("--aplicar", resume)
            self.assertIn("reprocesar --ruta-relativa", replay)
            self.assertIn("--sha256-de-finalización", replay)
            self.assertIn("transacción de la base de datos", evidence)
            for retired in ("estado-de-pausa", "reanudar", "--id-de-pausa"):
                self.assertNotIn(retired, resume + replay + evidence)
            self.assertNotIn("--campaign", resume + replay)

    def test_doctrine_choice_domains_match_the_validating_owner_guards(self):
        import ast
        from pathlib import Path

        tree = ast.parse((Path(__file__).resolve().parents[2] /
                          "kaizen_components/manage/rules_service.py").read_text(encoding="utf-8"))
        functions = {node.name: node for node in tree.body if isinstance(node, ast.FunctionDef)}
        target = [node for node in ast.walk(functions["_write"]) if isinstance(node, ast.Compare)
                  and isinstance(node.left, ast.Name) and node.left.id == "target"]
        item = next(ast.literal_eval(node.comparators[0]) for node in target if isinstance(node.ops[0], ast.NotEq))
        layout = next(ast.literal_eval(node.comparators[0]) for node in target if isinstance(node.ops[0], ast.In))
        recovery = [node for node in ast.walk(functions["_apply"]) if isinstance(node, ast.Compare)
                    and isinstance(node.left, ast.Subscript) and isinstance(node.left.slice, ast.Constant)
                    and node.left.slice.value == "recovery" and isinstance(node.ops[0], ast.NotIn)]
        self.assertEqual(DOMAINS["rule_create_target"], (item,))
        self.assertEqual(DOMAINS["rule_edit_target"], (item, *layout))
        self.assertEqual(len(recovery), 1)
        self.assertEqual(DOMAINS["publication_recovery"], ast.literal_eval(recovery[0].comparators[0]))

    def test_doctrine_aliases_preserve_nested_protocol_and_route_authority(self):
        with catalogue.using_language("spanish"):
            nested = {"items": [{"body": "número", "metadata": {"critical": ["all"]}}], "authorization": []}
            for area in ("rules", "definitions"):
                edit = LEAVES[("manage", area, "edit")]
                actual = normalize_payload(edit, {"destino": "número", "aplicación": nested})
                self.assertEqual(actual["target"], "number")
                self.assertIs(actual["application"], nested)
                create = LEAVES[("manage", area, "create")]
                self.assertEqual(normalize_payload(create, {"destino": "elemento"}), {"target": "item"})
                self.assertEqual(normalize_payload(create, {"destino": "número"}), {"target": "número"})
                recover = LEAVES[("manage", area, "hash")]
                self.assertEqual(normalize_payload(recover, {"recuperación": "restaurar"}), {"recovery": "restore"})
                for invalid in (True, None, {"opaque": "restaurar"}, ["restaurar"], "unknown"):
                    self.assertEqual(normalize_payload(recover, {"recuperación": invalid}), {"recovery": invalid})
                self.assertEqual(nested["items"][0]["body"], "número")

    def test_help_payload_examples_use_declared_aliases_and_preserve_nested_data(self):
        import json

        with catalogue.using_language("spanish"):
            for verb, filename in (("prepare", "request.json"), ("accept", "result.json")):
                details = catalogue.word("help.leaf.adapt.delegation." + verb)
                body = details.split(filename + ":\n", 1)[1].lstrip()
                payload, _ = json.JSONDecoder().raw_decode(body)
                self.assertTrue({"título", "resumen", "cuerpo"}.issubset(payload))
                actual = normalize_payload(LEAVES[("adapt", "delegation", verb)], payload)
                self.assertEqual(actual["title"], payload["título"])
                if verb == "prepare":
                    self.assertEqual(actual["payload_json"], {"verification": {"required_checks": ["unit_tests"]}})
            for area in ("rules", "definitions"):
                details = catalogue.word(f"doc.manage.{area}.detail")
                self.assertIn("--estado borrador", details)
                self.assertNotIn("--estado draft", details)
                self.assertIn('`destino: "elemento"`', details)
                self.assertIn("`items`, `documents`, `expected_heads` y `authorization`", details)
                self.assertIn("`{{critical:definitions}}`", details)
            self.assertIn("título, resumen, acción, destino, cuerpo opcional y ruta_destino", catalogue.word("field.plan.tasks"))
            self.assertIn('"respuesta"', catalogue.word("help.leaf.scope.answer.create"))

    def test_a_choice_collision_falls_back_to_english_for_that_key(self):
        def load(owner, language):
            name = f"{owner}.languages.{language}"
            if name == "kaizen_components.savmi.languages.collision":
                return ({"choice.executor.owner": "model"},)
            raise ModuleNotFoundError(name=name)

        with patch.object(catalogue, "load_parts", side_effect=load):
            with catalogue.using_language("collision"):
                self.assertEqual(catalogue.word("choice.executor.owner"), catalogue.ENGLISH_PACK["choice.executor.owner"])
                pack = catalogue._pack()
                assert isinstance(pack, catalogue._Pack)
                fallback = pack.fallbacks["choice.executor.owner"]
        self.assertEqual((fallback["language"], fallback["reason"]), ("collision", "collision"))


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "pure",
    "subjects": ["kaizen_components.savmi.choice_contract", "kaizen_components.savmi.choice_translation",
                 "kaizen_components.manage.service", "kaizen_components.manage.skill_dispatch",
                 "kaizen_components.skill_context_management.sync",
                 "kaizen_components.savmi.request", "kaizen_components.savmi.help_text"],
}
