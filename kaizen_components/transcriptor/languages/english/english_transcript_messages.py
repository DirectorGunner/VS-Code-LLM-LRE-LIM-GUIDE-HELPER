# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"messages"}
"""English transcript diagnostics and recovery messages for kaizen_components/transcriptor."""

PACK = {'runtime.scope.transcript_messages.artifact.kind': 'Unknown transcript artifact kind: {artifact}',
 'runtime.scope.transcript_messages.artifact.regular': 'Transcript artifact is not a plain regular file: '
                                                       '{path}',
 'runtime.scope.transcript_messages.captions.english': 'No English transcript found for this video. Verify '
                                                       'that English captions exist and retry `kaizen.py '
                                                       '{family} {area} {verb} {flag} <video_id>`.',
 'runtime.scope.transcript_messages.captions.timing': 'Invalid transcript timing value: {error}',
 'runtime.scope.transcript_messages.captions.token': 'This transcript requires a PoToken and cannot be '
                                                     'fetched without one.',
 'runtime.scope.transcript_messages.captions.unavailable': 'This video has no transcripts/captions '
                                                           'available (or they are disabled).',
 'runtime.scope.transcript_messages.captions.url': 'The selected caption track has no timedtext URL.',
 'runtime.scope.transcript_messages.captions.xml': 'Could not parse the transcript XML: {error}',
 'runtime.scope.transcript_messages.commit.failed': 'Could not commit transcript artifacts: '
                                                    '{error}{detail}',
 'runtime.scope.transcript_messages.commit.kind': 'Unknown staged artifact kind(s): {kinds}',
 'runtime.scope.transcript_messages.commit.reconcile': 'canonical artifact reconciliation failed for '
                                                       '{label}',
 'runtime.scope.transcript_messages.consent.cookie': "Hit YouTube's consent page and could not build a "
                                                     'consent cookie.',
 'runtime.scope.transcript_messages.consent.page': "Could not get past YouTube's consent page.",
 'runtime.scope.transcript_messages.input.video_id': 'Could not read an 11-character video ID from: '
                                                     '{value}',
 'runtime.scope.transcript_messages.label.artifact': 'transcript artifact',
 'runtime.scope.transcript_messages.label.channel': 'channel directory',
 'runtime.scope.transcript_messages.label.root': 'transcript root',
 'runtime.scope.transcript_messages.label.staged': 'staged artifact',
 'runtime.scope.transcript_messages.label.video': 'video directory',
 'runtime.scope.transcript_messages.layout.video_id': 'Output layout requires an 11-character YouTube '
                                                      'video ID.',
 'runtime.scope.transcript_messages.network.blocked': 'Socket blocked (WinError 10013 / EACCES): this host '
                                                      'denied outbound network access to this interpreter '
                                                      '({interpreter}). Likely causes: a sandboxed shell '
                                                      'blocking child-process networking, or a Windows '
                                                      'Firewall default-Block outbound policy whose allow '
                                                      'rule does not match this exe (rules go stale after '
                                                      'a disk/volume migration - re-save the rule). '
                                                      'Triage: PowerShell `Test-NetConnection '
                                                      'www.youtube.com -Port 443` succeeding while this '
                                                      'script fails confirms a per-exe block.',
 'runtime.scope.transcript_messages.network.http': 'YouTube request failed (HTTP {status}).',
 'runtime.scope.transcript_messages.network.rate_limit': 'YouTube is rate-limiting or blocking this IP '
                                                         '(HTTP 429). Try again later or from a different '
                                                         'network.',
 'runtime.scope.transcript_messages.network.socket': 'Network error: {error}',
 'runtime.scope.transcript_messages.network.url': 'Network error: {error}',
 'runtime.scope.transcript_messages.path.changed': 'Canonical video directory changed during preparation.',
 'runtime.scope.transcript_messages.path.containment': '{label} escapes transcript root: {path}',
 'runtime.scope.transcript_messages.path.directory': '{label} is not a directory: {path}',
 'runtime.scope.transcript_messages.path.inspect': 'Could not inspect output path {path}: {error}',
 'runtime.scope.transcript_messages.path.link': '{label} must not be a symlink or junction: {path}',
 'runtime.scope.transcript_messages.path.prepare': 'Could not prepare {label} {path}: {error}',
 'runtime.scope.transcript_messages.player.age': 'Video is age-restricted: {reason}',
 'runtime.scope.transcript_messages.player.api_key': 'Could not find the InnerTube API key (YouTube markup '
                                                     'may have changed).',
 'runtime.scope.transcript_messages.player.json': 'YouTube returned an unparsable player response: {error}',
 'runtime.scope.transcript_messages.player.recaptcha': 'YouTube served a reCAPTCHA - this IP is being '
                                                       'blocked.',
 'runtime.scope.transcript_messages.player.sign_in': 'YouTube requires sign-in (bot detection) for this '
                                                     'video.',
 'runtime.scope.transcript_messages.player.unavailable': 'Video is not playable: {reason}',
 'runtime.scope.transcript_messages.rollback.incomplete': '; rollback incomplete: {errors}',
 'runtime.scope.transcript_messages.rollback.item': '{label}: {error}',
 'runtime.scope.transcript_messages.rollback.join': '{left}, {right}',
 'runtime.scope.transcript_messages.rollback.stage': 'Could not stage transcript rollback copies: {error}',
 'runtime.scope.transcript_messages.stage.failed': 'Could not stage transcript artifacts: {error}',
 'runtime.scope.transcript_messages.stage.kind': 'Unknown rendered artifact kind(s): {kinds}',
 'runtime.scope.transcript_messages.stage.regular': 'Staged artifact is not a plain regular file: {path}'}
