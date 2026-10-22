"""Explicit formatted consumers under the choice.* message keys."""

SHARED_CHOICE_FORMAT_KEYS = frozenset({
    'choice.model_action.check',
    'choice.model_action.delete',
    'choice.model_action.relink',
    'choice.skill_host.both',
    'choice.skill_host.claude',
    'choice.skill_host.codex',
})
