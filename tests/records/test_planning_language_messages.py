"""Planning remedies change language while record and approval identities stay canonical."""
import copy
import importlib.util
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from kaizen_components.denials import KaizenDenied
from kaizen_components.savmi import catalogue


COMPONENT_ROOT = Path(catalogue.__file__).resolve().parents[2]
PROVENANCE = {"model_execution_id": "me_fixture", "machine_id_hash": "machine_fixture", "creator_kind": "model"}


class PlanningLanguageChecks(unittest.TestCase):
    def setUp(self):
        catalogue.forget()
        self.addCleanup(catalogue.forget)
        self.enterContext(patch.object(catalogue, "pack_name", return_value="english"))

    def denial(self, operation, *args, exit_code=2, **kwargs):
        with self.assertRaises(KaizenDenied) as caught:
            operation(*args, **kwargs)
        self.assertEqual(caught.exception.exit_code, exit_code)
        return caught.exception

    def record(self, **changes):
        return {"id": "record_fixture", "current_revision_id": "revision_fixture", "content_hash": "a" * 64,
                "state": "abandoned", "abandon_reason": "Owner bytes {keep} --id título", "abandoned_by": "owner_fixture",
                "plan_type": "research", "work_ids": [], **changes}

    def test_stale_goal_revision_keeps_identity_and_localizes_its_read_command(self):
        from kaizen_components.scope import goal_authoring

        current = self.record()
        connection = Mock()
        for language, action in (
            ("english", "read the goal's current revision with `scope goal return` and resubmit"),
            ("spanish", "lee la revisión actual del objetivo con `alcance objetivo devolver` y vuelve a enviar la solicitud"),
        ):
            with self.subTest(language=language), catalogue.using_language(language), \
                    patch.object(goal_authoring, "creator_provenance", return_value=SimpleNamespace(as_dict=lambda: PROVENANCE)), \
                    patch.object(goal_authoring, "_goal_row", return_value=current), \
                    patch.object(goal_authoring, "write_tx", side_effect=lambda operation: operation(connection, 0)):
                denied = self.denial(goal_authoring.revise_goal, "record_fixture", {"expected_revision_id": "old_revision"})
            self.assertEqual(denied.code, "DENIED_STALE_REVISION")
            self.assertEqual(denied.fields, {"expected_revision_id": "old_revision", "current_revision_id": "revision_fixture",
                                             "current_hash": "a" * 64, "required_action": action})
        connection.execute.assert_not_called()

    def test_reusable_order_guidance_switches_language_without_reimport(self):
        from kaizen_components.scope import task_order_records, program_authoring

        cases = (
            (task_order_records._task_ids, "task_ids", ("array of task ids", "lista de ids de tarea"), "scope plan return", "alcance plan devolver",
             ("name each task to move once", "nombra una sola vez cada tarea")),
            (program_authoring._plan_ids, "plan_ids", ("array of plan ids", "lista de ids de plan"), "scope program return", "alcance programa devolver",
             ("list every", "enumera exactamente una vez")),
        )
        for operation, field, schema, english_route, spanish_route, starts in cases:
            for language, route in (("english", english_route), ("spanish", spanish_route), ("english", english_route)):
                with self.subTest(field=field, language=language), catalogue.using_language(language):
                    denied = self.denial(operation, {field: []})
                self.assertEqual(denied.code, "DENIED_FIELD_VALUE")
                self.assertEqual(denied.fields["field"], field)
                self.assertEqual(denied.fields["expected"], schema[language != "english"])
                self.assertIn("`" + route + "`", denied.fields["required_action"])
                self.assertTrue(denied.fields["required_action"].startswith(starts[language != "english"]))

    def test_task_move_refusals_switch_language(self):
        from kaizen_components.scope import task_order_records, tasklist_revision

        members = [{"task_id": "t_first"}, {"task_id": "t_second"}]
        planned = [{"task": {"id": task_id}, "state": "completed"} for task_id in ("t_second", "t_first")]
        cases = (
            (lambda: task_order_records._anchor({"after_task_id": ""}), "DENIED_FIELD_VALUE",
             ("name as after_task_id a task of this plan that is not among task_ids, or leave it out to move the tasks first",
              "nombra como id_de_tarea_anterior una tarea de este plan que no esté entre ids_de_tareas, o déjalo fuera "
              "para mover las tareas al principio")),
            (lambda: tasklist_revision._require_settled_order(members, planned), "DENIED_TASK_SETTLED",
             ("move only ready tasks; completed and abandoned tasks keep the order they ran in",
              "mueve solo tareas ready; las tareas completadas y abandonadas conservan el orden en que se ejecutaron")),
        )
        for operation, code, actions in cases:
            for language, action in (("english", actions[0]), ("spanish", actions[1])):
                with self.subTest(code=code, language=language), catalogue.using_language(language):
                    denied = self.denial(operation)
                self.assertEqual((denied.code, denied.fields["required_action"]), (code, action))
        self.assertEqual(denied.fields["task_ids"], ["t_second", "t_first"])

    def test_a_stale_task_cursor_switches_language(self):
        from kaizen_components import plan_owned_task_records

        row = (6, "t_next", 2, 2, "Title", "Summary.", None, None, None, "ready", "tr_fixture", "time_fixture")
        for language, action in (
            ("english", "the plan's task order changed since this page; list again from the first page"),
            ("spanish", "el orden de las tareas del plan cambió desde esta página; vuelve a listar desde la primera página"),
        ):
            with self.subTest(language=language), catalogue.using_language(language), \
                    patch.object(plan_owned_task_records, "page_limit", return_value=100), \
                    patch.object(plan_owned_task_records, "decode_page_cursor", return_value=[5, 1, "t_first"]), \
                    patch.object(plan_owned_task_records, "fetch_all", return_value=[row]):
                denied = self.denial(plan_owned_task_records.list_tasks, "plan_fixture")
            self.assertEqual(denied.code, "DENIED_CURSOR_STALE")
            self.assertEqual(denied.fields, {"scope": "tasks:plan_fixture", "required_action": action})

    def test_goal_work_and_required_fields_keep_canonical_schema_names(self):
        from kaizen_components import goal_records

        with catalogue.using_language("spanish"):
            invalid = self.denial(goal_records._work_ids, {"work_ids": "p_fixture"})
            missing = self.denial(goal_records._definition, {})
        self.assertEqual(invalid.fields["expected"], "lista de ids de plan, programa e investigación")
        self.assertIn("`alcance plan buscar`", invalid.fields["required_action"])
        self.assertIn("`alcance programa buscar`", invalid.fields["required_action"])
        self.assertEqual(missing.fields, {"fields": ["title", "summary", "goal_text"],
                                         "required_action": "proporciona valores no vacíos para title, summary y goal_text"})

    def test_all_record_list_cursor_denials_preserve_machine_scope(self):
        from kaizen_components import goal_records, program_records, plan_aggregate_records, plan_owned_task_records

        cases = ((goal_records, goal_records.list_goals, (), "goals", [None, None]),
                 (program_records, program_records.list_programs, (), "programs", [None, None]),
                 (plan_aggregate_records, plan_aggregate_records.list_plans, (), "plans", [None, None, None]),
                 (plan_owned_task_records, plan_owned_task_records.list_tasks, ("plan_fixture",), "tasks:plan_fixture", [None, None, None]))
        for module, operation, args, scope, cursor in cases:
            with self.subTest(scope=scope), catalogue.using_language("spanish"), \
                    patch.object(module, "page_limit", return_value=100), \
                    patch.object(module, "decode_page_cursor", return_value=cursor), \
                    patch.object(module, "fetch_all") as fetch:
                denied = self.denial(operation, *args)
            self.assertEqual(denied.code, "DENIED_CURSOR_INVALID")
            self.assertEqual(denied.fields, {"scope": scope,
                                             "required_action": "usa el next_cursor exacto que devolvió esta acción de listado"})
            fetch.assert_not_called()

    def test_goal_and_program_abandonment_preserve_owner_reason_and_do_not_write(self):
        from kaizen_components.adapt import goal_lifecycle, program_lifecycle

        for module, operation in ((goal_lifecycle, goal_lifecycle._move_goal_state),
                                  (program_lifecycle, program_lifecycle._move_program_state)):
            current = self.record()
            original = copy.deepcopy(current)
            connection = Mock()
            with catalogue.using_language("spanish"):
                denied = self.denial(operation, connection, current, "complete", None, "time_fixture", PROVENANCE)
            self.assertEqual(denied.code, "DENIED_RECORD_ABANDONED")
            self.assertEqual(denied.fields["abandon_reason"], original["abandon_reason"])
            self.assertTrue(denied.fields["required_action"].endswith("abandonado antes de completarlo")
                            or denied.fields["required_action"].endswith("antes de implementarlo o completarlo"))
            self.assertEqual(current, original)
            connection.execute.assert_not_called()

    def test_plan_kind_changes_only_display_and_preserves_english_behavior(self):
        from kaizen_components.adapt import plan_lifecycle

        current = self.record()
        original = copy.deepcopy(current)
        for language, expected in (
            ("english", "revise the abandoned research before completing it"),
            ("spanish", "revisa el registro de investigación abandonado antes de completarlo"),
        ):
            connection = Mock()
            with catalogue.using_language(language):
                denied = self.denial(plan_lifecycle._move_plan_state, connection, current, "complete", None, "time_fixture", PROVENANCE)
            self.assertEqual(denied.fields, {"id": "record_fixture", "abandon_reason": original["abandon_reason"],
                                             "abandoned_by": "owner_fixture", "required_action": expected})
            self.assertEqual(current, original)
            connection.execute.assert_not_called()

    def test_repeated_kind_captures_keep_original_evaluation_count_and_order(self):
        from kaizen_components.adapt import plan_lifecycle

        events = []

        class ObservedKind:
            def __format__(self, specification):
                events.append(specification)
                return "research"

        current = self.record(state="ready", plan_type=ObservedKind())
        connection = Mock()
        with catalogue.using_language("spanish"), patch.object(plan_lifecycle, "_members", return_value=[{"task_id": "task_fixture"}]):
            denied = self.denial(plan_lifecycle._move_plan_state, connection, current, "complete", None, "time_fixture", PROVENANCE)
        self.assertEqual(events, [""])
        self.assertEqual(denied.code, "DENIED_RECORD_NOT_IMPLEMENTED")
        self.assertEqual(denied.fields["required_action"],
                         "completa o abandona primero cada tarea del registro de investigación; el estado completed solo sigue al "
                         "estado implemented, que la herramienta establece cuando cada tarea está completed o abandoned")
        connection.execute.assert_not_called()

    def test_completion_requires_implemented_state_in_both_languages(self):
        from kaizen_components.adapt import goal_lifecycle

        current = self.record(state="ready")
        for language, expected in (
            ("english", "implement the goal before completing it; completed follows only from implemented"),
            ("spanish", "implementa el objetivo antes de completarlo; el estado completed solo sigue al estado implemented"),
        ):
            connection = Mock()
            with catalogue.using_language(language):
                denied = self.denial(goal_lifecycle._move_goal_state, connection, current, "complete", None, "time_fixture", PROVENANCE)
            self.assertEqual(denied.code, "DENIED_RECORD_NOT_IMPLEMENTED")
            self.assertEqual(denied.fields, {"id": "record_fixture", "state": "ready", "required_action": expected})
            connection.execute.assert_not_called()

    def test_task_transition_refuses_abandoned_parent_without_changing_task(self):
        from kaizen_components.adapt import task_lifecycle

        task = self.record(id="task_fixture", plan_id="plan_fixture", state="ready")
        plan = self.record(id="plan_fixture")
        connection = Mock()
        with catalogue.using_language("spanish"), \
                patch.object(task_lifecycle, "creator_provenance", return_value=SimpleNamespace(as_dict=lambda: PROVENANCE)), \
                patch.object(task_lifecycle, "_task_row", return_value=task), \
                patch.object(task_lifecycle, "_plan_row", return_value=plan):
            denied = self.denial(task_lifecycle._transition_task_conn, connection, "task_fixture",
                                 {"expected_revision_id": "revision_fixture", "expected_plan_revision_id": "revision_fixture"}, "complete")
        self.assertEqual(denied.code, "DENIED_RECORD_ABANDONED")
        self.assertEqual(denied.fields["abandon_reason"], plan["abandon_reason"])
        self.assertEqual(denied.fields["required_action"], "revisa el plan abandonado al que pertenecen las tareas antes de modificarlas")
        self.assertEqual(task["state"], "ready")
        connection.execute.assert_not_called()

    def test_resume_note_limit_and_owner_text_remain_utf8_based(self):
        from kaizen_components.adapt import program_resume

        original = "Nota del propietario {field} --id"
        for language in ("english", "spanish"):
            with catalogue.using_language(language):
                self.assertEqual(program_resume._resume_context({"resume_context": original}), original)
                denied = self.denial(program_resume._resume_context, {"resume_context": "ñ" * 4097})
            self.assertEqual(denied.code, "DENIED_RESUME_CONTEXT_LIMIT")
            self.assertEqual(denied.fields["observed_bytes"], 8194)
            self.assertEqual(denied.fields["limit_bytes"], 8192)
            self.assertIn("do not duplicate" if language == "english" else "no dupliques", denied.fields["required_action"])

    def test_checkpoint_identifier_capture_preserves_literal_braces_and_flag_text(self):
        from kaizen_components.adapt import program_resume

        field = "campo{original} --id"
        with catalogue.using_language("spanish"):
            denied = self.denial(program_resume._nullable_id, {field: 7}, field)
        self.assertEqual(denied.fields, {"field": field, "expected": "cadena no vacía o null",
                                         "required_action": "proporciona campo{original} --id como una cadena de texto no vacía, o null"})

    def test_group_collision_localizes_command_but_preserves_captured_identifier(self):
        from kaizen_components import program_records

        identifier = "prg_{owner} --id"
        connection = Mock()
        connection.execute.return_value.fetchone.return_value = (identifier,)
        with catalogue.using_language("spanish"):
            denied = self.denial(program_records._reject_group_collision, connection, "group_fixture", "another_program")
        self.assertEqual(denied.code, "DENIED_GROUP_PROGRAM_EXISTS")
        self.assertEqual(denied.fields["program_id"], identifier)
        self.assertEqual(denied.fields["required_action"],
                         "un grupo de planes contiene un programa; modifícalo con `alcance programa revisar --id prg_{owner} --id`")

    def test_completion_question_aliases_preserve_canonical_prefix_and_shared_sql(self):
        from kaizen_components.adapt.completion_authority import _require_owner_completion_authority
        from kaizen_components.plan_aggregate_records import COMPLETION_QUESTION_PREFIX

        self.assertEqual(COMPLETION_QUESTION_PREFIX, "Is this plan complete?")
        captured_queries = []
        for language in ("english", "spanish"):
            connection = Mock()
            connection.execute.return_value.fetchone.return_value = None
            with catalogue.using_language(language):
                denied = self.denial(_require_owner_completion_authority, connection, "record_fixture", "b" * 64)
            self.assertEqual(denied.code, "DENIED_COMPLETION_NOT_OWNER_AUTHORIZED")
            self.assertEqual(denied.fields["content_hash"], "b" * 64)
            prefix = 'Is this plan complete?' if language == 'english' else '¿Está completo este plan?'
            self.assertIn('"' + prefix + ' ..."', denied.fields["required_action"])
            self.assertIn("decision=approved" if language == 'english' else "decisión=aprobado", denied.fields["required_action"])
            self.assertIn("scope question ask" if language == "english" else "alcance pregunta preguntar", denied.fields["required_action"])
            captured_queries.append(connection.execute.call_args)
        self.assertEqual(captured_queries[0], captured_queries[1])
        self.assertEqual(captured_queries[0].args[1], ("record_fixture", "Is this plan complete?%", "¿Está completo este plan?%"))

    def test_completion_approval_still_requires_exact_decision_status_and_hash(self):
        from kaizen_components.adapt.completion_authority import _require_owner_completion_authority

        for language in ("english", "spanish"):
            for row, accepted in ((('approved', 'answered', 'c' * 64), True),
                                  (('approved', 'answered', 'd' * 64), False),
                                  (('rejected', 'answered', 'c' * 64), False),
                                  (('approved', 'unanswered', 'c' * 64), False)):
                with self.subTest(language=language, row=row), catalogue.using_language(language):
                    connection = Mock()
                    connection.execute.return_value.fetchone.return_value = row
                    if accepted:
                        self.assertIsNone(_require_owner_completion_authority(connection, "record_fixture", "c" * 64))
                    else:
                        self.denial(_require_owner_completion_authority, connection, "record_fixture", "c" * 64)
                    self.assertEqual(connection.execute.call_count, 1)
                    self.assertTrue(connection.execute.call_args.args[0].startswith("SELECT"))

    def test_resume_of_a_settled_plan_names_the_way_back(self):
        from kaizen_components import db
        from kaizen_components.adapt import plan_resume

        fields = {"plan_type": "plan", "plan_group_id": None, "title": "Título", "summary": "s", "body": "b",
                  "executor": "model", "design_spec_json": None, "doctrine_ids": None}
        revision = ("revision_fixture", "plan_fixture", "2026-10-08T00:00:00Z", 1, *fields.values(),
                    "a" * 64, None, "me_fixture", "machine_fixture", "model", 0)
        connection = Mock()
        connection.execute.return_value.fetchone.return_value = revision
        self.enterContext(patch.object(db, "read_retry", lambda fn, **kwargs: fn(connection)))
        expected = {
            "english": {
                "implemented": "complete the implemented plan, or revise it to add tasks before resuming",
                "completed": "revise the completed plan to add tasks before resuming",
                "abandoned": "revise the abandoned plan before resuming it",
            },
            "spanish": {
                "implemented": "completa el registro de plan implementado, o revísalo para añadir tareas antes de "
                               "reanudarlo",
                "completed": "revisa el registro de plan completado para añadir tareas antes de reanudarlo",
                "abandoned": "revisa el registro de plan abandonado antes de reanudarlo",
            },
        }
        for language, sentences in expected.items():
            for state, required_action in sentences.items():
                plan = {"id": "plan_fixture", "state": state, "current_revision_id": "revision_fixture",
                        "abandon_reason": "by owner", "abandoned_by": "owner_fixture", **fields}
                with catalogue.using_language(language), patch.object(plan_resume, "_plan_row", return_value=plan):
                    denied = self.denial(plan_resume.resume_standalone_plan, "plan_fixture")
                self.assertEqual(denied.code, "DENIED_STANDALONE_PLAN_NOT_EXECUTABLE")
                self.assertEqual(denied.fields["required_action"], required_action, (language, state))
                self.assertEqual(denied.fields["state"], state)
        self.assertEqual(denied.fields["abandon_reason"], "by owner")

    def test_canonical_corruption_reason_is_not_localized(self):
        from kaizen_components.adapt.plan_resume import _resume_corrupt

        for language in ("english", "spanish"):
            with catalogue.using_language(language):
                denied = self.denial(_resume_corrupt, "plan_fixture", "current_task_order_sparse", exit_code=1,
                                     observed_order=[1, 3], expected_order=[1, 2])
            self.assertEqual(denied.fields, {"record_type": "standalone_plan_resume", "record_id": "plan_fixture",
                                             "reason": "current_task_order_sparse", "observed_order": [1, 3], "expected_order": [1, 2]})

    def test_generated_program_definition_and_insert_values_do_not_translate(self):
        from kaizen_components import program_records

        saved = []
        for language in ("english", "spanish"):
            connection = Mock()
            connection.execute.return_value.fetchall.return_value = [("plan_a", "rev_a"), ("plan_b", "rev_b")]
            with catalogue.using_language(language), patch.object(program_records, "_group_program", return_value=None), \
                    patch.object(program_records, "new_id", side_effect=lambda prefix: prefix + "_fixed"), \
                    patch.object(program_records, "_validated_members", return_value=[]), \
                    patch.object(program_records, "_insert_program_revision", return_value="e" * 64) as insert:
                result = program_records.admit_member_conn(connection, "group_fixture", "time_fixture", PROVENANCE)
            saved.append((copy.deepcopy(insert.call_args.kwargs), connection.execute.call_args, result))
        self.assertEqual(saved[0], saved[1])
        self.assertEqual(saved[0][0]["fields"], {"plan_group_id": "group_fixture", "title": "Program group_fixture",
                                               "summary": "The plan and research records of group group_fixture, in creation order.", "body": ""})

    def test_constant_owners_do_not_resolve_language_during_import(self):
        for relative in ("scope/task_order_records.py", "scope/program_authoring.py", "goal_records.py"):
            name = "kaizen_components._planning_language_import_fixture"
            spec = importlib.util.spec_from_file_location(name, COMPONENT_ROOT / relative)
            module = importlib.util.module_from_spec(spec)
            with self.subTest(module=relative), patch.dict(sys.modules, {name: module}), \
                    patch.object(sys, "dont_write_bytecode", True), \
                    patch.object(catalogue, "fallback_word", side_effect=AssertionError("eager language resolution")):
                spec.loader.exec_module(module)


KAIZEN_TEST_DECLARATIONS = {
    "lane": "core", "effect": "pure",
    "subjects": ["kaizen_components.scope.task_creation", "kaizen_components.scope.task_order_records",
                 "kaizen_components.scope.tasklist_revision", "kaizen_components.scope.goal_authoring", "kaizen_components.scope.program_authoring",
                 "kaizen_components.adapt.goal_lifecycle", "kaizen_components.adapt.program_lifecycle",
                 "kaizen_components.adapt.plan_lifecycle", "kaizen_components.adapt.task_lifecycle",
                 "kaizen_components.adapt.program_resume", "kaizen_components.adapt.plan_resume",
                 "kaizen_components.adapt.completion_authority", "kaizen_components.goal_records",
                 "kaizen_components.program_records", "kaizen_components.plan_aggregate_records",
                 "kaizen_components.plan_owned_task_records"],
}
