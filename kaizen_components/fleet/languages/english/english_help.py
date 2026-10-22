# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"messages"}
"""English help, diagnostic and recovery sentences for kaizen_components/fleet."""

PACK = {
'runtime.manage.adapters.fleet.node_missing': 'read `{command_manage_fleet_search}` and resubmit with a '
                                               'listed node id',
'runtime.manage.fleet_messages.dispatch.lease': 'hold the granted lease on scope_key before dispatching',
 'runtime.manage.fleet_messages.dispatch.missing': 'request the dispatch first (no remote_dispatches row)',
 'runtime.manage.fleet_messages.dispatch.terminal': 'a terminal dispatch (completed/failed/canceled) '
                                                    'cannot be canceled',
 'runtime.manage.fleet_messages.dispatch.transition': 'a dispatch in state {state} cannot transition to '
                                                      '{marker}',
 'runtime.manage.fleet_messages.event.ignored': 'ignored coord event has no persisted row',
 'runtime.manage.fleet_messages.event.timestamp': 'coord event created_at must be a valid ISO datetime',
 'runtime.manage.fleet_messages.holder.exited': 'the fleet holder exited between the liveness check and '
                                                'the send; retry the op',
 'runtime.manage.fleet_messages.holder.lock': 'route fleet operations through the holder; retry after it '
                                              'releases fleet.db',
 'runtime.manage.fleet_messages.holder.token': 'the daemon is live but no control token is present; '
                                               'restart the daemon',
 'runtime.manage.fleet_messages.identity.node': 'run an explicit fleet write/start operation to establish '
                                                'node identity',
 'runtime.manage.fleet_messages.identity.project': 'run an explicit fleet write/start operation to '
                                                   'establish project identity',
 'runtime.manage.fleet_messages.input.action': 'resubmit `{command}` with an {flag} body naming {field} as '
                                               '{choices}',
 'runtime.manage.fleet_messages.input.integer': '{field} must be an integer',
 'runtime.manage.fleet_messages.input.role': 'resubmit `{command}` with an {flag} body naming {field} as '
                                             '{choices}',
 'runtime.manage.fleet_messages.mode.off': 'Fleet verbs are off on this machine. Set KAIZEN_DIST_MODE to observe '
                                           'or active only when the owner asks for a fleet.',
 'runtime.manage.fleet_messages.reconcile.overlap': "iso work overlaps another node's authoritative hold; "
                                                    'resolve the surfaced fork ({options}, recommend '
                                                    '{recommendation}): the tree was NOT merged',
 'runtime.manage.fleet_messages.store.held': 'a live supervisor daemon holds the fleet.db handle',
 'runtime.manage.fleet_messages.store.initialize': 'No fleet exists on this machine. Start one only when the '
                                                   'owner asks for a fleet.',
 'runtime.manage.fleet_messages.store.loopback': 'route the op through the daemon loopback; do not open a '
                                                 'second fleet.db handle',
 'runtime.manage.fleet_messages.store.recovery': 'run an explicit fleet recovery/start operation before '
                                                 'existing-only reads',
 'runtime.manage.fleet_messages.store.retry': 'standby or retry later; fleet.db is disposable '
                                              '(re-bootstrap from hub)',
 'runtime.manage.fleet_messages.store.schema': 'No fleet exists on this machine. Start one only when the '
                                               'owner asks for a fleet.',
 'runtime.manage.fleet_messages.transport.empty': 'provide a local path, ssh remote, or a tailnet http(s) '
                                                  'remote',
 'runtime.manage.fleet_messages.transport.fetch': 'verify the hub is reachable over the tailnet, or add a '
                                                  'live peer remote',
 'runtime.manage.fleet_messages.transport.scheme': 'use a local path, ssh remote, or a tailnet http(s) '
                                                   'remote',
 'runtime.manage.fleet_messages.transport.tailnet': 'plain http(s) git is allowed ONLY over the tailnet '
                                                    '(host ends in the tailnet suffix AND on_tailnet()); '
                                                    'use ssh or a local path otherwise'
}
