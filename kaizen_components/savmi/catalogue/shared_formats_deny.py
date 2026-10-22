"""Explicit formatted consumers under the deny.* message keys."""

SHARED_DENY_FORMAT_KEYS = frozenset({
    'deny.answer_evidence_action',
    'deny.area_required',
    'deny.engine_delete_not_confirmed',
    'deny.flag_no_value',
    'deny.flag_value_double_dash',
    'deny.gotcha_permission_not_confirmed',
    'deny.help_placement',
    'deny.json_invalid',
    'deny.selectors_exact',
    'deny.unanswered_count',
    'deny.unanswered_order',
    'deny.unanswered_outputfile',
    'deny.unanswered_report_path',
    'deny.unanswered_report_unidentified',
    'deny.unanswered_report_write',
    'deny.verb_required',
})
