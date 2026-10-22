"""Declared `--input_json` body fields per leaf, so help states the whole contract a call must meet.

Each entry is read from the writer that enforces it: the writer's allowed set names the fields, its
required reads name the mandatory subset, and optional is the difference. A field is declared only
when the writer reads it. A leaf that declares `--input_json` and reads no field declares an empty
body, and help says so. Every payload leaf is declared here; a lookup of an undeclared leaf fails
loudly rather than rendering a guess."""


from __future__ import annotations


from kaizen_components.savmi.input_types import LeafInputs


from kaizen_components.scope.inputs import LEAF_INPUTS as _SCOPE


from kaizen_components.adapt.inputs import LEAF_INPUTS as _ADAPT


from kaizen_components.verify.inputs import LEAF_INPUTS as _VERIFY


from kaizen_components.manage.inputs import LEAF_INPUTS as _MANAGE


from kaizen_components.improve.inputs import LEAF_INPUTS as _IMPROVE


_FAMILY_INPUTS = {
    "scope": _SCOPE,
    "adapt": _ADAPT,
    "verify": _VERIFY,
    "manage": _MANAGE,
    "improve": _IMPROVE,
}


# Preserve the declared entry order, followed by generated Manage declarations.
_INPUT_ORDER = (
    ('improve', 'blocker_eval', 'create'),
    ('improve', 'lab_case', 'create'),
    ('verify', 'delegation', 'record'),
    ('verify', 'source', 'record'),
    ('verify', 'research', 'record'),
    ('verify', 'delegation', 'check'),
    ('scope', 'annotation', 'add'),
    ('scope', 'annotation', 'revise'),
    ('scope', 'answer', 'create'),
    ('scope', 'answer', 'revise'),
    ('scope', 'goal', 'create'),
    ('scope', 'goal', 'revise'),
    ('scope', 'plan', 'create'),
    ('scope', 'plan', 'revise'),
    ('scope', 'plan', 'task_reorder'),
    ('scope', 'research', 'create'),
    ('scope', 'research', 'revise'),
    ('scope', 'program', 'create'),
    ('scope', 'program', 'revise'),
    ('scope', 'program', 'reorder'),
    ('scope', 'question', 'ask'),
    ('scope', 'question', 'revise'),
    ('scope', 'source', 'assess'),
    ('scope', 'task', 'create'),
    ('scope', 'task', 'revise'),
    ('scope', 'task', 'delete'),
    ('scope', 'plan', 'draft_add'),
    ('scope', 'plan', 'draft_insert'),
    ('scope', 'plan', 'draft_revise'),
    ('scope', 'plan', 'draft_remove'),
    ('scope', 'plan', 'draft_move'),
    ('scope', 'plan', 'draft_promote'),
    ('adapt', 'annotation', 'add'),
    ('adapt', 'annotation', 'revise'),
    ('adapt', 'blocker', 'create'),
    ('adapt', 'blocker', 'resolve'),
    ('adapt', 'blocker', 'reopen'),
    ('adapt', 'blocker', 'supersede'),
    ('adapt', 'delegation', 'prepare'),
    ('adapt', 'delegation', 'accept'),
    ('adapt', 'goal', 'implement'),
    ('adapt', 'goal', 'complete'),
    ('adapt', 'goal', 'abandon'),
    ('adapt', 'learning', 'create'),
    ('adapt', 'learning', 'revise'),
    ('adapt', 'plan', 'complete'),
    ('adapt', 'plan', 'abandon'),
    ('adapt', 'research', 'complete'),
    ('adapt', 'research', 'abandon'),
    ('adapt', 'program', 'checkpoint'),
    ('adapt', 'program', 'discover'),
    ('adapt', 'program', 'complete'),
    ('adapt', 'program', 'abandon'),
    ('adapt', 'source', 'conform'),
    ('adapt', 'source', 'submit'),
    ('adapt', 'task', 'complete'),
    ('adapt', 'task', 'abandon'),
    ('verify', 'annotation', 'add'),
    ('verify', 'annotation', 'revise'),
    ('verify', 'audit', 'lint'),
    ('verify', 'audit', 'contract_lint'),
    ('verify', 'audit', 'pii_scan'),
    ('verify', 'configuration', 'check'),
    ('verify', 'database', 'check'),
    ('verify', 'learned', 'create'),
    ('verify', 'learned', 'trace'),
    ('verify', 'skill', 'check'),
    ('verify', 'source', 'check'),
    ('verify', 'test', 'run'),
    ('manage', 'annotation', 'add'),
    ('manage', 'annotation', 'revise'),
    ('manage', 'annotation', 'purge'),
    ('manage', 'bootstrap', 'sync'),
    ('manage', 'configuration', 'sync'),
    ('manage', 'configuration', 'prune'),
    ('manage', 'database', 'reconcile'),
    ('manage', 'database', 'purge'),
    ('manage', 'database', 'backup'),
    ('manage', 'database', 'restore'),
    ('manage', 'report', 'create'),
    ('manage', 'cli', 'commands'),
    ('manage', 'database', 'schema'),
    ('manage', 'fleet', 'register'),
    ('manage', 'fleet', 'reconcile'),
    ('manage', 'gotcha', 'create'),
    ('manage', 'gotcha', 'revise'),
    ('manage', 'gotcha', 'purge'),
    ('manage', 'harness', 'reconcile'),
    ('manage', 'projects', 'initialize'),
    ('manage', 'intake', 'register'),
    ('manage', 'intake', 'stage'),
    ('manage', 'intake', 'admit'),
    ('manage', 'intake', 'reconcile'),
    ('manage', 'kaizen_session', 'mutate'),
    ('manage', 'model', 'register'),
    ('manage', 'model', 'probe'),
    ('manage', 'model', 'purge'),
    ('manage', 'model', 'reconcile'),
    ('manage', 'profile', 'create'),
    ('manage', 'profile', 'revise'),
    ('manage', 'profile', 'select'),
    ('manage', 'provider_session', 'register'),
    ('manage', 'provider_session', 'group'),
    ('manage', 'provider_session', 'reconcile'),
    ('manage', 'provider_session', 'separate'),
    ('manage', 'runtime', 'start'),
    ('manage', 'runtime', 'stop'),
    ('manage', 'runtime', 'reconcile'),
    ('manage', 'skills', 'register'),
    ('manage', 'skills', 'rebuild'),
    ('manage', 'skills', 'reconcile'),
    ('manage', 'vector', 'rebuild'),
    ('manage', 'vector', 'activate'),
    ('manage', 'vector', 'reconcile'),
    ('manage', 'vector', 'prune'),
    ('manage', 'workflow', 'register'),
    ('manage', 'workflow', 'reconcile'),
    ('improve', 'annotation', 'add'),
    ('improve', 'annotation', 'revise'),
    ('improve', 'lab', 'propose'),
    ('improve', 'lab', 'run'),
    ('improve', 'lab', 'record'),
    ('improve', 'retrospective', 'create'),
    ('improve', 'retrospective', 'revise'),
    ('improve', 'retrospective', 'purge'),
    ('manage', 'rules', 'hash'),
    ('manage', 'rules', 'create'),
    ('manage', 'rules', 'edit'),
    ('manage', 'rules', 'sync'),
    ('manage', 'definitions', 'hash'),
    ('manage', 'definitions', 'create'),
    ('manage', 'definitions', 'edit'),
    ('manage', 'definitions', 'sync'),
)


LEAF_INPUTS: dict[tuple[str, str, str], LeafInputs] = {
    key: _FAMILY_INPUTS[key[0]][key] for key in _INPUT_ORDER
}


def inputs_for(family: str, area: str, verb: str) -> LeafInputs:
    """The declared body contract for one leaf; an undeclared payload leaf is a contract error."""

    return LEAF_INPUTS[(family, area, verb)]
