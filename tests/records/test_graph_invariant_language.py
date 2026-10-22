"""Graph corruption diagnostics retain assertion semantics and canonical evidence."""
import dis
import unittest
from types import CodeType, SimpleNamespace
from unittest.mock import patch

from kaizen_components import message_display
from kaizen_components.graph.knowledge import assemble, layout, revision
from kaizen_components.savmi import catalogue, runner

OPAQUE = 'nodo ñ {literal} --help'


class GraphInvariantLanguage(unittest.TestCase):
    def setUp(self):
        catalogue.forget()
        self.addCleanup(catalogue.forget)
        self.enterContext(patch.object(catalogue, 'pack_name', return_value='english'))

    def failure(self, callback, *args, **kwargs):
        with self.assertRaises(AssertionError) as caught:
            callback(*args, **kwargs)
        self.assertIs(type(caught.exception), AssertionError)
        return caught.exception

    def languages(self, error, canonical, spanish):
        for language, expected in [('english', canonical), ('spanish', spanish), ('english', canonical)]:
            with catalogue.using_language(language):
                self.assertEqual(message_display.render_error(error), expected)
            self.assertEqual((str(error), error.args), (canonical, (canonical,)))

    def test_unknown_unresolved_reason_keeps_opaque_reason(self):
        graph = SimpleNamespace(unresolved={'node': [('call', 1, 'target', OPAQUE, ())]})
        error = self.failure(assemble.unresolved_rows, [graph], 'node')
        self.languages(error, 'unknown reason ' + OPAQUE, 'Motivo desconocido: ' + OPAQUE)

    def test_assemble_refuses_edge_endpoints_missing_from_revision(self):
        graph = SimpleNamespace(nodes={})
        edge = {'s': 'source', 't': 'target', 'intervals': [[1, None]]}
        with patch.object(assemble, 'edge_rows', return_value=[edge]), \
                patch.object(assemble, 'place', return_value=({}, {}, {})), \
                patch.object(assemble, 'component_identity') as component_identity:
            error = self.failure(assemble.assemble, [graph], [], {}, {}, {}, {}, None)
        self.languages(error, 'edge endpoints alive', 'Los extremos de la arista deben estar presentes en la revisión')
        component_identity.assert_not_called()

    def test_placement_refuses_a_missing_plane_position(self):
        with patch.object(layout, 'plane', return_value={}):
            error = self.failure(layout.place, {'node': {'parent': None}}, [])
        self.languages(error, 'every node placed', 'Todos los nodos deben estar ubicados')

    def test_sibling_links_refuse_unknown_endpoints(self):
        error = self.failure(layout.sibling_links, {}, [(OPAQUE, 'target')])
        self.languages(error, 'edge end outside the union ' + OPAQUE + ' target',
                       'Extremo de arista fuera de la unión: ' + OPAQUE + ' target')

    def test_spectral_order_refuses_incomplete_eigensolver_result(self):
        corrupted = layout.np.array([[0.0, 1.0], [1.0, 0.0]])
        with patch.object(layout.np.linalg, 'eigh', return_value=(None, corrupted)):
            error = self.failure(layout.spectral_order, ['a', 'b', 'c'], {'a': {'b': 1}})
        self.languages(error, 'every child ordered once', 'Cada nodo hijo debe aparecer una sola vez en el orden')

    def test_symbol_parent_must_exist(self):
        graph = revision.Revision([], {})
        error = self.failure(graph.add_symbol, 'owner.py', 'child', 'function', OPAQUE)
        self.languages(error, 'symbol parent missing ' + OPAQUE, 'Falta el nodo padre del símbolo: ' + OPAQUE)
        self.assertEqual(graph.nodes, {})

    def test_extract_refuses_dangling_edges_with_original_bound(self):
        graph = revision.Revision([], {})
        edges = [(OPAQUE, str(index), 'call') for index in range(4)]
        graph.edges = dict.fromkeys(edges)
        with patch.object(revision, 'resolve_python'):
            error = self.failure(graph.extract)
        self.languages(error, 'dangling edges ' + str(edges[:3]), 'Aristas sin extremos válidos: ' + str(edges[:3]))
        self.assertEqual(list(graph.edges), edges)

    def test_extract_refuses_unresolved_site_on_unknown_node(self):
        graph = revision.Revision([], {})
        graph.unresolved[OPAQUE] = []
        with patch.object(revision, 'resolve_python'):
            error = self.failure(graph.extract)
        self.languages(error, 'unresolved site on an unknown node ' + OPAQUE,
                       'Sitio sin resolver en un nodo desconocido: ' + OPAQUE)
        self.assertEqual(graph.unresolved, {OPAQUE: []})

    def test_successful_graph_values_remain_canonical(self):
        graph = revision.Revision([], {})
        graph.nodes['parent'] = {'kind': 'file'}
        with catalogue.using_language('spanish'):
            self.assertEqual(graph.add_symbol('owner.py', 'child', 'function', 'parent'), 'parent::child')
            self.assertEqual(layout.sibling_links({'a': {'parent': None}}, [('a', 'a')]), {})
            self.assertEqual(layout.spectral_order(['b', 'a'], {}), ['a', 'b'])
            positions, plane, descendants = layout.place({'a': {'parent': None}}, [])
        self.assertEqual(positions, {'a': (0.0, 0.0, 220.0)})
        self.assertEqual(set(plane), {'a'})
        self.assertEqual(descendants, {'a': 0})
        self.assertEqual(graph.nodes['parent::child']['kind'], 'function')

    def test_endpoint_formatting_runs_once_in_original_order(self):
        calls = []
        class Endpoint:
            def __init__(self, name):
                self.name = name
            def __format__(self, specification):
                calls.append((self.name, specification))
                return self.name
        error = self.failure(layout.sibling_links, {}, [(Endpoint('first'), Endpoint('second'))])
        self.languages(error, 'edge end outside the union first second', 'Extremo de arista fuera de la unión: first second')
        self.assertEqual(calls, [('first', ''), ('second', '')])

    def test_edited_and_unowned_assertions_stay_opaque(self):
        owned = self.failure(layout.sibling_links, {}, [('source', 'target')])
        owned.args = (OPAQUE,)
        with catalogue.using_language('spanish'):
            self.assertEqual(message_display.render_error(owned), OPAQUE)
            unknown = AssertionError('every node placed')
            self.assertEqual(message_display.render_error(unknown), str(unknown))

    def test_generic_runner_keeps_json_canonical_and_translates_human_message(self):
        error = self.failure(layout.sibling_links, {}, [('source', 'target')])
        for as_json in (False, True):
            with catalogue.using_language('spanish'), patch.object(runner, 'parse', return_value=object()), \
                    patch.object(runner, '_execute', side_effect=error), patch.object(runner, 'emit_error_warned', return_value=1) as emit:
                result = runner.savmi_main(['--output_json'] if as_json else [])
            payload = emit.call_args.args[0]
            self.assertEqual(result, 1)
            self.assertEqual(emit.call_args.kwargs, {'as_json': as_json})
            self.assertEqual((payload['status'], payload['code'], payload['exit_code']), ('ERROR', 'ERROR_UNEXPECTED', 1))
            self.assertEqual(payload['message'], str(error) if as_json else 'Extremo de arista fuera de la unión: source target')

    def test_optimized_guards_omit_predicate_and_diagnostics_like_assert(self):
        original = 'def check():\n    assert condition(), f"edge end outside the union {first()} {second()}"\n    return "ok"\n'
        translated = ('def check():\n    if __debug__ and not (condition()):\n'
                      '        raise display_exception(AssertionError, "graph.invariant.edge_union", '
                      'source=owned_capture(first()), target=owned_capture(second()))\n    return "ok"\n')
        for optimize in (0, 1):
            results = []
            for source in (original, translated):
                module = compile(source, '<graph assertion contract>', 'exec', optimize=optimize)
                function = next(value for value in module.co_consts if isinstance(value, CodeType))
                instructions = list(dis.get_instructions(function))
                observed = [(index, item.argval) for index, item in enumerate(instructions)
                            if item.opname == 'LOAD_GLOBAL' and item.argval in {'condition', 'first', 'second'}]
                self.assertEqual([name for _, name in observed], [] if optimize else ['condition', 'first', 'second'])
                if optimize:
                    self.assertTrue(all(item.opname in {'RESUME', 'NOP', 'LOAD_CONST', 'RETURN_VALUE', 'RETURN_CONST'}
                                        for item in instructions))
                    results.append([(item.opname, item.argval) for item in instructions if item.opname not in {'RESUME', 'NOP'}])
                else:
                    self.assertTrue(any(item.opname.startswith('POP_JUMP') for item in instructions[observed[0][0]:observed[1][0]]))
                    self.assertTrue(any(item.opname == 'RAISE_VARARGS' for item in instructions))
            if optimize:
                self.assertEqual(results[0], results[1])


KAIZEN_TEST_DECLARATIONS = {
    'lane': 'core', 'effect': 'pure',
    'subjects': ['kaizen_components.graph.knowledge.assemble', 'kaizen_components.graph.knowledge.layout',
                 'kaizen_components.graph.knowledge.revision', 'kaizen_components.savmi.runner'],
}
