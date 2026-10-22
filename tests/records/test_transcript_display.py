"""Transcript display preserves source evidence and artifact behavior without network or disk writes."""
from contextlib import redirect_stderr
import io
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
import urllib.error

from kaizen_components.transcriptor import yt_transcript as transcript
from kaizen_components.transcriptor import yt_transcript_paths as paths
from kaizen_components.denials import KaizenDenied
from kaizen_components.denial_display import render_denial
from kaizen_components.message_display import render_error
from kaizen_components.savmi import catalogue, runner
from kaizen_components.scope import service


class TranscriptDisplayChecks(unittest.TestCase):
    def setUp(self):
        catalogue.forget()
        self.addCleanup(catalogue.forget)
        self.enterContext(patch.object(catalogue, 'pack_name', return_value='english'))

    def _error(self, operation):
        with self.assertRaises(paths.TranscriptError) as caught:
            operation()
        return caught.exception

    def _owned(self, error, canonical, fragment):
        self.assertEqual(error.args, (canonical,))
        with catalogue.using_language('english'):
            self.assertEqual(render_error(error), canonical)
        with catalogue.using_language('spanish'):
            self.assertIn(fragment, render_error(error))
        self.assertEqual(error.args, (canonical,))

    def test_input_and_artifact_errors_keep_exact_repr_and_args(self):
        value = "no válido {x}'"
        error = self._error(lambda: transcript.extract_video_id(value))
        self._owned(error, 'Could not read an 11-character video ID from: ' + repr(value), 'ID de video de 11 caracteres')
        error = self._error(lambda: paths.transcript_artifact_name('abcdefghijk', value))
        self._owned(error, 'Unknown transcript artifact kind: ' + repr(value), 'Tipo de archivo de transcripción desconocido')
        error = self._error(lambda: paths._require_video_id('bad'))
        self._owned(error, 'Output layout requires an 11-character YouTube video ID.', 'estructura de salida')

    def test_path_error_formats_each_opaque_capture_once_in_original_order(self):
        events = []

        class OpaquePath:
            def __fspath__(self):
                return 'opaque-path'

            def __format__(self, specification):
                events.append(('path', specification))
                return 'ruta {ñ}'

        class OpaqueError(OSError):
            def __format__(self, specification):
                events.append(('error', specification))
                return 'provider {ñ}'

        with patch.object(paths.os, 'lstat', side_effect=OpaqueError('external')):
            error = self._error(lambda: paths._is_link_or_reparse(OpaquePath()))
        self._owned(error, 'Could not inspect output path ruta {ñ}: provider {ñ}', 'ruta de salida ruta {ñ}: provider {ñ}')
        self.assertEqual(events, [('path', ''), ('error', '')])

    def test_owned_directory_labels_localize_but_identical_caller_labels_stay_opaque(self):
        root = Path('root {ñ}')
        with patch.object(paths, '_is_link_or_reparse', return_value=True), \
                patch.object(paths, '_lexists', return_value=True):
            owned = self._error(lambda: paths.prepare_output_paths(root, 'abcdefghijk', 'title', 'channel'))
            opaque = self._error(lambda: paths._require_plain_directory(root, 'transcript root'))
        canonical = 'transcript root must not be a symlink or junction: ' + str(root)
        self._owned(owned, canonical, 'raíz de transcripciones no debe ser')
        with catalogue.using_language('spanish'):
            self.assertTrue(render_error(opaque).startswith('transcript root no debe ser'))
        self.assertEqual(opaque.args, owned.args)

    def test_stage_wrapper_retains_nested_ownership_and_cleanup(self):
        owned = self._error(lambda: paths._require_video_id('bad'))
        for failure, fragment in [(owned, 'estructura de salida'),
                                  (RuntimeError(str(owned)), str(owned))]:
            with patch.object(paths, '_require_existing_output_hierarchy', side_effect=failure), \
                    patch.object(paths, '_cleanup_paths') as cleanup:
                error = self._error(lambda: paths.stage_artifacts(Path('unused'), {}))
            self._owned(error, 'Could not stage transcript artifacts: ' + str(failure), fragment)
            cleanup.assert_called_once_with([])

    def test_commit_rollback_projection_keeps_order_labels_and_cleanup(self):
        root = Path('root/channel/video')
        outputs = {'directory': root, **{label: root / (label + '.json') for label in ('manual', 'generated', 'comparison')}}
        staged = {'manual': root / 'staged.tmp'}
        failure = self._error(lambda: paths._require_video_id('bad'))
        replace, unlink = Mock(), Mock(side_effect=failure)
        with patch.object(paths, '_require_existing_output_hierarchy'), \
                patch.object(paths, '_require_contained'), \
                patch.object(paths, '_require_plain_artifact_or_missing'), \
                patch.object(paths, '_is_link_or_reparse', return_value=False), \
                patch.object(Path, 'is_file', return_value=True), \
                patch.object(paths, '_lexists', side_effect=[False, False, False, False, False, False, True, False, False]), \
                patch.object(paths, '_cleanup_paths') as cleanup:
            error = self._error(lambda: paths.commit_staged_artifacts(outputs, staged, replace_func=replace, unlink_func=unlink))
        canonical = ('Could not commit transcript artifacts: canonical artifact reconciliation failed for manual'
                     '; rollback incomplete: manual: ' + str(failure))
        self._owned(error, canonical, 'restauración incompleta: manual: La estructura de salida')
        with catalogue.using_language('spanish'):
            self.assertIn('falló la conciliación del archivo canónico de manual', render_error(error))
        replace.assert_called_once_with(str(staged['manual']), str(outputs['manual']))
        unlink.assert_called_once_with(str(outputs['manual']))
        cleanup.assert_called_once_with([staged['manual']])

    def test_network_failures_use_mocked_opener_and_keep_request_bytes(self):
        cases = [
            (urllib.error.HTTPError('https://example.invalid', 429, 'opaque', {}, None),
             'YouTube is rate-limiting or blocking this IP (HTTP 429). Try again later or from a different network.', 'limitando las solicitudes'),
            (urllib.error.HTTPError('https://example.invalid', 403, 'opaque', {}, None),
             'YouTube request failed (HTTP 403).', 'solicitud a YouTube falló'),
            (urllib.error.URLError('provider {ñ}'), 'Network error: provider {ñ}', 'Error de red: provider {ñ}'),
            (OSError('provider {ñ}'), 'Network error: provider {ñ}', 'Error de red: provider {ñ}'),
        ]
        for failure, canonical, fragment in cases:
            opener = SimpleNamespace(open=Mock(side_effect=failure))
            error = self._error(lambda: transcript._request(opener, 'https://example.invalid/?key=opaque', b'{}', 'application/json'))
            self._owned(error, canonical, fragment)
            request = opener.open.call_args.args[0]
            self.assertEqual(request.full_url, 'https://example.invalid/?key=opaque')
            self.assertEqual(request.data, b'{}')
            self.assertEqual(request.get_header('Accept-language'), 'en-US')
            self.assertEqual(request.method, 'POST')
            self.assertEqual(opener.open.call_args.kwargs, {'timeout': 30})

    def test_player_and_caption_failures_keep_provider_text_opaque(self):
        reason = 'Video is age-restricted: provider {ñ}'
        player = {'playabilityStatus': {'status': 'AGE_CHECK_REQUIRED', 'reason': reason}}
        error = self._error(lambda: transcript.extract_caption_tracks(player, 'abcdefghijk'))
        self._owned(error, 'Video is age-restricted: ' + reason, 'restricción de edad: ' + reason)
        for operation, canonical, fragment in [
            (lambda: transcript.extract_api_key('class="g-recaptcha"'), 'YouTube served a reCAPTCHA - this IP is being blocked.', 'mostró un reCAPTCHA'),
            (lambda: transcript.fetch_snippets(None, {}), 'The selected caption track has no timedtext URL.', 'pista de subtítulos'),
        ]:
            self._owned(self._error(operation), canonical, fragment)
        with patch.object(transcript, '_get', return_value='<bad'):
            error = self._error(lambda: transcript.fetch_snippets(None, {'baseUrl': 'https://example.invalid'}))
        self.assertTrue(str(error).startswith('Could not parse the transcript XML: '))
        with catalogue.using_language('spanish'):
            self.assertTrue(render_error(error).startswith('No se pudo interpretar el XML de la transcripción: '))

    def test_missing_english_tracks_display_only_admitted_recovery_without_artifact_effect(self):
        track = {'languageCode': 'es', 'baseUrl': 'opaque'}
        with patch.object(transcript, '_caption_tracks', return_value=(object(), {}, [track])), \
                patch.object(transcript, 'ensure_transcript_root') as root:
            error = self._error(lambda: transcript.fetch_video_transcripts('abcdefghijk'))
        canonical = 'No English transcript found for this video. Run with --list to see what is available.'
        self.assertEqual(error.args, (canonical,))
        root.assert_not_called()
        for language in ('english', 'spanish'):
            with catalogue.using_language(language):
                shown = render_error(error)
                command = ' '.join(catalogue.word(key) for key in ('family.scope', 'area.source', 'verb.transcript', 'flag.yt'))
            self.assertIn('kaizen.py ' + command + ' <video_id>', shown)
            self.assertNotIn('--list', shown)
        self.assertEqual(error.args, (canonical,))

    def test_scope_wrapper_preserves_canonical_denial_and_projects_actual_human_output(self):
        error = self._error(lambda: paths._require_video_id('bad'))
        with patch.object(transcript, 'fetch_video_transcripts', side_effect=error), self.assertRaises(KaizenDenied) as caught:
            service._source_transcript(None, {'-yt': 'abcdefghijk'})
        denied = caught.exception
        self.assertIs(denied.__cause__, error)
        self.assertEqual(denied.fields['message'], str(error))
        canonical = denied.payload()
        for structured in (False, True):
            stream = io.StringIO()
            with catalogue.using_language('spanish'), redirect_stderr(stream), \
                    patch.object(runner, '_resolve_service', return_value=Mock(side_effect=denied)):
                args = ['scope', 'source', 'transcript', '-yt', 'abcdefghijk'] + (['--output_json'] if structured else [])
                self.assertEqual(runner.savmi_main(args), 1)
            if structured:
                self.assertEqual(json.loads(stream.getvalue()), {**canonical, 'exit_code': 1})
            else:
                self.assertIn('estructura de salida', stream.getvalue())
            self.assertEqual(denied.payload(), canonical)

    def test_scope_wrapper_does_not_format_opaque_exception_or_guess_ownership(self):
        class OpaqueError(paths.TranscriptError):
            def __format__(self, specification):
                raise AssertionError('the public wrapper originally uses str only')

        error = OpaqueError('Output layout requires an 11-character YouTube video ID.')
        with patch.object(transcript, 'fetch_video_transcripts', side_effect=error), self.assertRaises(KaizenDenied) as caught:
            service._source_transcript(None, {'-yt': 'abcdefghijk'})
        with catalogue.using_language('spanish'):
            self.assertEqual(render_denial(caught.exception)['message'], str(error))

    def test_caption_selection_and_generated_artifact_bytes_do_not_follow_display_language(self):
        track = {'languageCode': 'en', 'name': {'runs': [{'text': 'English {ñ}'}]}}
        snippets = [{'text': 'opaque {ñ}', 'start': 0.0, 'duration': 1.0}]
        tracks = [{'languageCode': 'es'}, track, {'languageCode': 'en-US'}]
        snapshots = []
        for language in ('english', 'spanish'):
            with catalogue.using_language(language):
                selected = transcript._english(tracks, False)
                self.assertIs(selected, track)
                payload = transcript.build_transcript(track, snippets, 'abcdefghijk', 'manual', 'title {ñ}', 'channel {ñ}', 'identity')
                snapshots.append((json.dumps(payload, ensure_ascii=False), transcript.build_comparison(payload, payload, 'abcdefghijk')))
        self.assertEqual(snapshots[0], snapshots[1])
        self.assertIn('English {ñ}', snapshots[0][0])
        self.assertIn('# Transcript comparison', snapshots[0][1])


KAIZEN_TEST_DECLARATIONS = {
    'lane': 'core', 'effect': 'pure',
    'subjects': ['kaizen_components.transcriptor.yt_transcript', 'kaizen_components.transcriptor.yt_transcript_paths',
                 'kaizen_components.scope.service'],
}
