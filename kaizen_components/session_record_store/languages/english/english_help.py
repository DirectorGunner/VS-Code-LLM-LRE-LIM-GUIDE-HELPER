# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"messages"}
"""English help, diagnostic and recovery sentences for kaizen_components/session_record_store."""

PACK = {
'runtime.manage.session.choice_or': ' or ',
 'runtime.manage.session.durable_missing': 'name an existing durable session',
 'runtime.manage.session.mutation_empty': 'name what to change in change_state or change_rating',
 'runtime.manage.session.mutation_target': 'name the session to mutate in by_session_id',
 'runtime.manage.session.rating_invalid': 'name one of {value}, or {CLEAR_RATING} to remove the rating',
 'runtime.manage.session.state_not_settable': 'only the lifecycle opens a session and only a run failure '
                                              'fails one; set {value}',
'runtime.manage.session_intake.approval.identity': 'check the approval id',
 'runtime.manage.session_intake.approval.once': 'an approval is decided once, and current_state holds the '
                                                'decision that landed',
 'runtime.manage.session_intake.lifecycle.attach': 'attach targets an existing session, so check the '
                                                   'session id with `{family} {area} {verb} {flag} '
                                                   '<session id>`',
 'runtime.manage.session_intake.lifecycle.harness': 'pass a registered harness id (see `kaizen.py {family} '
                                                    '{area} {verb}`), or omit it when the harness is '
                                                    'unknown',
 'runtime.manage.session_intake.lifecycle.open': 'open the session with `kaizen.py {daemon} {session} '
                                                 '{start}` first',
 'runtime.manage.session_intake.lifecycle.profile': 'pass the immutable id of an existing profile, or omit '
                                                    'it to record the session under the built-in default '
                                                    'profile',
'runtime.manage.profile.action': 'name action list, show or set in the {flag_input_json} payload',
 'runtime.manage.profile.name_required': 'name the profile in the name field of the {flag_input_json} '
                                         'payload, for example plan',
 'runtime.manage.profile.permission_mode': 'payload permission_mode must be plan|ask|agent|full',
 'runtime.manage.profile.profile_missing': 'seed it by naming action set in the {flag_input_json} payload, '
                                           'or list the existing profiles',
 'runtime.manage.profile.root_database': 'the db folder can never be a designated write root',
 'runtime.manage.profile.root_empty': 'each designated root must be a non-empty data-root-relative path',
 'runtime.manage.profile.root_escape': 'a designated root must resolve to a directory strictly inside the '
                                       'data root (no traversal/junction escape)',
 'runtime.manage.profile.root_missing': 'a designated root must already exist under the data root',
 'runtime.manage.profile.roots_shape': 'designated_write_roots must be a JSON list of data-root-relative '
                                       'paths'
}
