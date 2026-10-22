"""Explicit formatted consumers under the daemon.* message keys."""

SHARED_DAEMON_FORMAT_KEYS = frozenset({
    'daemon.command.session',
    'daemon.root.daemon',
    'daemon.session.start',
    'daemon.answers.action',
    'daemon.approve.action',
    'daemon.error.action',
    'daemon.profile.full_confirmation',
    'daemon.profile.local_auth_invalid',
    'daemon.profile.permission_invalid',
    'daemon.profile.vendor_auth_invalid',
    'daemon.request.attach_fields',
    'daemon.request.attach_fleet',
    'daemon.request.list_controller_invalid',
    'daemon.request.orchestrate_fields',
    'daemon.session_remedy.claude_turn_limit',
    'daemon.session_remedy.close_busy',
    'daemon.supervisor.already_running',
    'daemon.supervisor.workspace_absolute',
    'daemon.supervisor.workspace_canonical',
})
