"""Public probe display is bilingual while snapshots and private callers remain canonical."""
import copy
import io
import json
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from kaizen_components import backend_registry, model_monitor as monitor, model_monitor_display as monitor_display, output
from kaizen_components.manage import service
from kaizen_components.savmi import catalogue


class MonitorMessageChecks(unittest.TestCase):
    def setUp(self):
        catalogue.forget()
        self.addCleanup(catalogue.forget)
        self.enterContext(patch.object(catalogue, 'pack_name', return_value='english'))
        clock = self.enterContext(patch.object(monitor_display, 'datetime'))
        clock.now.return_value.strftime.return_value = '2026-10-02 09:40:00'

    def snapshot(self):
        return {
            'status': 'OK', 'gpu': {'available': False, 'reason': 'Opaque ñ (provider)'},
            'gpu_processes': {'available': True, 'procs': []},
            'ollama': {'reachable': True, 'loaded': []},
            'backends': [{'lane': 'embed', 'configured': False}], 'recent': [],
        }

    def test_default_and_english_human_render_preserve_exact_terminal_text(self):
        snapshot = self.snapshot()
        before = copy.deepcopy(snapshot)
        expected = (
            'Agent Kaizen: backend monitor   2026-10-02 09:40:00   [one-shot]\n'
            'GPU:  nvidia-smi unavailable (Opaque ñ (provider))\n\n'
            'Live GPU model processes (system-wide):\n'
            '  none (no python/ollama/comfyui process on the GPU)\n\n'
            'Ollama-resident models (system-wide):  none resident\n\n'
            'Recent Kaizen model calls:  none recorded\n\n'
            "This project's backend config: none set (embed/text/rerank/pii unconfigured)"
        )
        with catalogue.using_language('english'):
            self.assertEqual(monitor_display.render(snapshot, interval=None, human=True), expected)
        with catalogue.using_language('spanish'):
            self.assertEqual(monitor_display.render(snapshot, interval=None), expected)
            translated = monitor_display.render(snapshot, interval=None, human=True)
        self.assertIn('monitor de motores', translated)
        self.assertIn('ninguna registrada', translated)
        self.assertIn('Opaque ñ (provider)', translated)
        self.assertEqual(snapshot, before)

    def test_default_render_never_selects_active_language(self):
        with patch.object(monitor_display.display, 'render', side_effect=AssertionError('active lookup')):
            result = monitor_display.render(self.snapshot(), interval=2.5)
        self.assertIn('[watch 2.5s]', result)

    def test_rich_human_snapshot_preserves_units_identifiers_and_values(self):
        snapshot = self.snapshot()
        snapshot['gpu'] = {'available': True, 'devices': [
            {'index': 0, 'name': 'GPU-ñ', 'temp_c': 67, 'fan_pct': 25, 'util_pct': 80,
             'mem_used_mb': 300, 'mem_total_mb': 2048, 'power_w': 44, 'power_limit_w': 150}]}
        snapshot['gpu_processes']['procs'] = [{'kind': 'torch', 'pid': 321, 'name': 'python.exe', 'gpu_util_pct': 27}]
        snapshot['ollama']['loaded'] = [{'model': 'opaque/model:latest', 'size_vram_mb': 1024, 'keep_alive': '4m 30s'},
                                        {'model': 'opaque/second'}]
        snapshot['recent'] = [{'created_at': '2026-10-02T09:39:00Z', 'lane': 'text', 'model': 'opaque/model', 'latency_ms': 15}]
        snapshot['backends'] = [
            {'lane': 'off_lane', 'configured': False},
            {'lane': 'ready_lane', 'configured': True, 'reachable': True},
            {'lane': 'bad_lane', 'configured': True, 'reachable': False, 'probe_reason': 'private reason'},
            {'lane': 'loaded_lane', 'configured': True, 'backend': 'ollama', 'model': 'opaque/model'},
            {'lane': 'idle_lane', 'configured': True, 'backend': 'ollama', 'model': 'opaque/absent'},
            {'lane': 'armed_lane', 'configured': True, 'backend': 'torch'},
        ]
        before = copy.deepcopy(snapshot)
        with catalogue.using_language('spanish'):
            text = monitor_display.render(snapshot, interval=None, human=True)
            canonical = monitor_display.render(snapshot, interval=None)
        for expected in ('GPU0 GPU-ñ  67C  ventilador 25%  uso 80%  VRAM 300/2048 MB  44W/150W',
                         'python.exe', '321', 'mem n/d', 'uso 27%', 'vence en 4m 30s', 'permanencia ?',
                         'opaque/model:latest', '09:39:00', '15ms', 'off_lane=desactivado', 'ready_lane=listo',
                         'bad_lane=inaccesible', 'loaded_lane=cargado', 'idle_lane=inactivo', 'armed_lane=preparado'):
            self.assertIn(expected, text)
        self.assertNotIn('private reason', text)
        self.assertIn('off_lane=off', canonical)
        self.assertIn('mem n/a', canonical)
        self.assertEqual(snapshot, before)

    def test_missing_gpu_reason_and_ollama_endpoint_translate_only_labels(self):
        snapshot = self.snapshot()
        snapshot['gpu'] = {'available': False}
        snapshot['gpu_processes'] = {'available': False}
        snapshot['ollama'] = {'reachable': False, 'endpoint': 'http://127.0.0.1:11434/private/ñ'}
        with catalogue.using_language('spanish'):
            text = monitor_display.render(snapshot, interval=None, human=True)
        self.assertIn('no encontrado', text)
        self.assertIn('inaccesible en http://127.0.0.1:11434/private/ñ', text)
        self.assertIn('  nvidia-smi no disponible', text)

    def test_gpu_owned_fallback_keeps_json_and_opaque_matching_stderr_distinct(self):
        proc = SimpleNamespace(returncode=1, stderr='', stdout='')
        with patch.object(monitor.subprocess, 'run', return_value=proc) as run:
            owned = monitor.gpu_snapshot()
            proc.stderr = 'nvidia-smi non-zero exit'
            opaque = monitor.gpu_snapshot()
        self.assertEqual(run.call_count, 2)
        canonical = {'available': False, 'reason': 'nvidia-smi non-zero exit'}
        self.assertEqual(owned, canonical)
        self.assertEqual(opaque, canonical)
        self.assertEqual(json.loads(json.dumps(owned)), canonical)
        with catalogue.using_language('spanish'):
            for source in (owned, owned.copy(), copy.deepcopy(owned)):
                snapshot = self.snapshot()
                snapshot['gpu'] = source
                self.assertIn('código distinto de cero', monitor_display.render(snapshot, interval=None, human=True))
            for source in (opaque, dict(owned), json.loads(json.dumps(owned))):
                snapshot['gpu'] = source
                self.assertIn('(nvidia-smi non-zero exit)', monitor_display.render(snapshot, interval=None, human=True))

    def test_supplied_stderr_truncation_and_absence_keep_original_snapshot(self):
        proc = SimpleNamespace(returncode=1, stderr='  ' + 'ñ' * 205 + '  ', stdout='')
        with patch.object(monitor.subprocess, 'run', return_value=proc):
            self.assertEqual(monitor.gpu_snapshot(), {'available': False, 'reason': 'ñ' * 200})
            proc.stderr = '   '
            self.assertEqual(monitor.gpu_snapshot(), {'available': False, 'reason': ''})
        with patch.object(monitor.subprocess, 'run', side_effect=FileNotFoundError):
            self.assertEqual(monitor.gpu_snapshot(), {'available': False, 'reason': 'FileNotFoundError'})

    def test_public_probe_collects_once_and_json_retains_existing_canonical_message(self):
        canonical = self.snapshot()
        endings = {'status': 'OK', 'records': [{'id': 'opaque', 'reason': 'provider detail'}]}
        results = []
        for as_json in (False, True):
            with catalogue.using_language('spanish'), patch.object(service, '_payload', return_value={}), \
                    patch.object(monitor, 'collect', side_effect=lambda _args: copy.deepcopy(canonical)) as collect, \
                    patch.object(backend_registry, 'probe_endpoints', return_value=copy.deepcopy(endings)) as probe:
                result = service._model(SimpleNamespace(area='model'), 'probe', {'--output_json': as_json})
            collect.assert_called_once()
            probe.assert_called_once_with()
            args = collect.call_args.args[0]
            self.assertEqual((args.probe, args.watch, args.hold), (True, False, 0))
            self.assertEqual({k: v for k, v in result.items() if k not in {'message', 'endpoints'}}, canonical)
            self.assertEqual(result['endpoints'], endings)
            stream = io.StringIO()
            with patch('sys.stdout', stream):
                self.assertEqual(output.emit(result, as_json=as_json), 0)
            if as_json:
                self.assertEqual(json.loads(stream.getvalue()), result)
                self.assertIn('backend monitor', result['message'])
            else:
                self.assertIn('monitor de motores', stream.getvalue())
            results.append(result)
        self.assertEqual({k: v for k, v in results[0].items() if k != 'message'},
                         {k: v for k, v in results[1].items() if k != 'message'})

    def test_public_single_endpoint_does_not_collect_monitor(self):
        expected = {'status': 'OK', 'record': {'id': 'opaque/ñ'}}
        with patch.object(service, '_payload', return_value={}), patch.object(monitor, 'collect') as collect, \
                patch.object(backend_registry, 'probe_endpoints', return_value=expected) as probe:
            result = service._model(SimpleNamespace(area='model'), 'probe', {'--id': 'opaque/ñ'})
        self.assertIs(result, expected)
        collect.assert_not_called()
        probe.assert_called_once_with('opaque/ñ')

    def test_original_json_snapshot_mode_does_not_render(self):
        snapshot = self.snapshot()
        with patch.object(monitor, 'collect', return_value=snapshot) as collect, patch.object(monitor_display, 'render') as render:
            result = monitor.model_monitor(SimpleNamespace(json=True, human=True))
        self.assertIs(result, snapshot)
        collect.assert_called_once()
        render.assert_not_called()

    def test_opaque_formatting_occurs_once_in_original_device_order(self):
        events = []

        class Value:
            def __init__(self, name):
                self.name = name

            def __format__(self, specification):
                events.append((self.name, specification))
                return self.name

        snapshot = self.snapshot()
        snapshot['gpu'] = {'available': True, 'devices': [{
            'index': Value('index'), 'name': Value('name'), 'temp_c': Value('temperature'),
            'fan_pct': Value('fan'), 'util_pct': Value('util'), 'mem_used_mb': Value('used'),
            'mem_total_mb': Value('total'), 'power_w': Value('power'), 'power_limit_w': Value('limit')}]}
        with catalogue.using_language('spanish'):
            monitor_display.render(snapshot, interval=None, human=True)
        self.assertEqual(events, [(name, '') for name in ('index', 'name', 'temperature', 'fan', 'util', 'used', 'total', 'power', 'limit')])


KAIZEN_TEST_DECLARATIONS = {
    'lane': 'core', 'effect': 'pure',
    'subjects': ['kaizen_components.model_monitor', 'kaizen_components.model_monitor_display',
                 'kaizen_components.manage.service'],
}
