"""Canonical campaign exceptions with deferred, source-owned human display metadata."""
from __future__ import annotations

from kaizen_components.message_display import E, Capture, Message, attach, capture, render_error


MESSAGES = {'campaign.message.reprocessing.active_claim': ('cannot reprocess a file a worker holds: {rel}', ('rel',)),
 'campaign.message.reprocessing.authority_unavailable': ('reprocessing authority unavailable: {exc}',
                                                         ('exc',)),
 'campaign.message.reprocessing.completion_required': ('a finished file needs --completion-sha256 naming its '
                                                       'current completion record',
                                                       ()),
 'campaign.message.reprocessing.fresh_rejection_required': ('reprocessing a finished file requires a fresh '
                                                            'rejection or an invalid completion record; a '
                                                            'clean completion is refused',
                                                            ()),
 'campaign.message.reprocessing.manifest_relation_required': ('reprocessing requires an exact manifest '
                                                              'relation',
                                                              ()),
 'campaign.message.reprocessing.nothing_to_return': ('{rel} is already waiting to be authored; nothing to '
                                                     'reprocess',
                                                     ('rel',)),
 'campaign.message.reprocessing.record_digest_mismatch': ('--completion-sha256 does not match the current '
                                                          'completion record',
                                                          ()),
 'campaign.message.reprocessing.task_unregistered': ('the campaign database has no author task for {rel}',
                                                     ('rel',)),
 'campaign.message.submission.input_outside': ('{label} must stay below the campaign root: {resolved}',
                                               ('label', 'resolved')),
 'campaign.message.submission.manifest_relation': ('rel is not in the source manifest: {canonical}',
                                                   ('canonical',)),
 'campaign.message.submission.patch_load': ('cannot load strict patch submission from {resolved}: {exc}',
                                            ('resolved', 'exc')),
 'campaign.message.submission.patch_order': ('patches must be an ordered array', ()),
 'campaign.message.submission.patch_top_level': ('patch submission must have exactly the top-level key '
                                                 "'patches'",
                                                 ()),
 'campaign.message.submission.report_outside': ('report destination escapes report root: {target}',
                                                ('target',)),
 'campaign.message.submission.report_write': ('cannot write report {target}: {exc}', ('target', 'exc')),
 'campaign.message.submission.review_pass': ('semantic review is not an exact PASS for this submission', ()),
 'campaign.message.submission.review_schema': ('semantic review has an invalid schema', ()),
 'campaign.message.submission.review_unneeded': ('unchanged technical content does not accept a semantic '
                                                 'review receipt',
                                                 ()),
 'campaign.message.submission.source_outside': ('source rel escapes configured source root: {rel}', ('rel',)),
 'campaign.message.submission.source_refused': ('source refused before any author call, {codes}: {rel}',
                                                ('codes', 'rel')),
 'campaign.message.submission.verifier_authority': ('deterministic verifier returned mismatched source '
                                                    'authority',
                                                    ()),
 'campaign.message.submission.working_outside': ('working destination escapes root: {target}', ('target',))}


RUNTIME_WORDS = {
    'campaign.message.reprocessing.completion_required':
        {'flag_completion_sha256': 'campaign.flag.completion-sha256'},
    'campaign.message.reprocessing.record_digest_mismatch':
        {'flag_completion_sha256': 'campaign.flag.completion-sha256'},
}


DISPLAY_LABELS = {'campaign.message.submission.input_outside': {'label': {'patch submission': 'campaign.message.label.patch_submission',
                                                         'semantic review': 'campaign.message.label.semantic_review'}}}


CANONICAL_WORDS = {
    'campaign.flag.completion-sha256': '--completion-sha256',
}


def exception(error_type: type[E], key: str, *, _canonical_template: str | None = None, **values) -> E:
    """Retain original exception bytes and snapshot explicit nested display ownership once."""
    template, fields = MESSAGES[key]
    if set(values) != set(fields):
        raise ValueError((key, "capture fields", tuple(values), fields))
    if _canonical_template is not None and _canonical_template != template:
        return error_type(_canonical_template.format(**values))
    captured = {name: capture(value) for name, value in values.items()}
    canonical = template.format(**{name: value.canonical for name, value in captured.items()})
    result = error_type(canonical)
    for name, word_key in RUNTIME_WORDS.get(key, {}).items():
        canonical_word = CANONICAL_WORDS[word_key]
        captured[name] = Capture(canonical_word, Message(word_key, (), canonical_word))
    for name, labels in DISPLAY_LABELS.get(key, {}).items():
        label = captured[name]
        label_key = labels.get(label.canonical)
        if label_key is not None:
            captured[name] = Capture(label.canonical, Message(label_key, (), label.canonical))
    return attach(result, Message(key, tuple(captured.items()), canonical))
