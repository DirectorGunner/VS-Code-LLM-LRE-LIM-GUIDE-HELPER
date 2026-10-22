"""Manage family CLI input contracts."""

from __future__ import annotations

from kaizen_components.savmi.input_fields import (
    _ANNOTATION_OPTIONAL,
    _ANNOTATION_REQUIRED,
)
from kaizen_components.savmi.input_types import (
    Field,
    LeafInputs,
)

_ENDPOINT: Field = ("endpoint", "field.endpoint.help")


_PROBE_TIMEOUT: Field = ("probe_timeout", "field.probe_timeout.help")


_REPORT_OPTIONAL: tuple[Field, ...] = (("query", "field.report.query"), ("limit", "field.report.limit"), ("scope", "field.report.scope"), ("severity", "field.report.severity"),
    ("actionability", "field.report.actionability"))


_PROFILE: tuple[Field, ...] = (("action", "field.profile.action"), ("name", "field.profile.name"), ("permission_mode", "field.profile.permission_mode"),
    ("designated_write_roots", "field.profile.designated_write_roots"), ("summary", "field.profile.summary"))


_MODEL: tuple[Field, ...] = (("target_id", "field.model.target_id"), ("model_id", "field.model.model_id"), ("path", "field.model.path"), ("workspace_root", "field.model.workspace_root"))


_SKILL: tuple[Field, ...] = (("action", "field.skill.action"), ("skill", "field.skill.skill"), ("store_root", "field.skill.store_root"), ("host", "field.skill.host"),
    ("confirm_plan", "field.skill.confirm_plan"))


_GOTCHA_REVISION: tuple[Field, ...] = (("status", "field.gotcha.status"), ("summary", "field.gotcha.summary"), ("body", "field.gotcha.body"), ("fix_plan_id", "field.gotcha.fix_plan_id"))


_RUNTIME: tuple[Field, ...] = (_ENDPOINT, ("timeout", "field.runtime.timeout"))


LEAF_INPUTS: dict[tuple[str, str, str], LeafInputs] = {
    ('manage', 'annotation', 'add'): LeafInputs(required=(*_ANNOTATION_REQUIRED,), optional=(*_ANNOTATION_OPTIONAL, ("replaces_annotation_id", "field.annotation.replaces_annotation_id"))),
    ('manage', 'annotation', 'revise'): LeafInputs(required=(*_ANNOTATION_REQUIRED,), optional=(*_ANNOTATION_OPTIONAL,)),
    ('manage', 'annotation', 'purge'): LeafInputs(required=(("annotation_ids", "input.manage.annotation.purge.annotation_ids"),)),
    ('manage', 'bootstrap', 'sync'): LeafInputs(optional=(("authorization", "input.manage.bootstrap.sync.authorization"),)),
    ('manage', 'configuration', 'sync'): LeafInputs(),
    ('manage', 'configuration', 'prune'): LeafInputs(),
    ('manage', 'database', 'reconcile'): LeafInputs(optional=(("repair_empty_planning", "input.manage.database.reconcile.repair_empty_planning"),)),
    ('manage', 'database', 'purge'): LeafInputs(required=(("action", "input.manage.database.purge.action"),), optional=(("targets", "input.manage.database.purge.targets"),
        ("confirm_plan", "input.manage.database.purge.confirm_plan"))),
    ('manage', 'database', 'backup'): LeafInputs(),
    ('manage', 'database', 'restore'): LeafInputs(optional=(("action", "input.manage.database.restore.action"), ("backup_dir", "input.manage.database.restore.backup_dir"),
        ("confirm_plan", "input.manage.database.restore.confirm_plan"), ("accept_missing_rescue", "input.manage.database.restore.accept_missing_rescue"),
        ("reason", "input.manage.database.restore.reason"))),
    ('manage', 'report', 'create'): LeafInputs(required=(("kind", "input.manage.report.create.kind"),), optional=(*_REPORT_OPTIONAL,)),
    ('manage', 'cli', 'commands'): LeafInputs(),
    ('manage', 'database', 'schema'): LeafInputs(),
    ('manage', 'fleet', 'register'): LeafInputs(required=(("role", "input.manage.fleet.register.role"),), optional=(("tailnet_name", "input.manage.fleet.register.tailnet_name"),
        ("capabilities", "input.manage.fleet.register.capabilities"), ("summary", "input.manage.fleet.register.summary"))),
    ('manage', 'fleet', 'reconcile'): LeafInputs(optional=(("action", "input.manage.fleet.reconcile.action"), ("hub_remote", "input.manage.fleet.reconcile.hub_remote"),
        ("stale_after_s", "input.manage.fleet.reconcile.stale_after_s"), ("skew_margin_s", "input.manage.fleet.reconcile.skew_margin_s"), ("summary", "input.manage.fleet.reconcile.summary"))),
    ('manage', 'gotcha', 'create'): LeafInputs(required=(("learned_id", "input.manage.gotcha.create.learned_id"), ("title", "input.manage.gotcha.create.title"),
        ("summary", "input.manage.gotcha.create.summary"), ("body", "input.manage.gotcha.create.body")), optional=(("fix_plan_id", "input.manage.gotcha.create.fix_plan_id"),),
        record_type="gotcha"),
    ('manage', 'gotcha', 'revise'): LeafInputs(optional=(*_GOTCHA_REVISION,)),
    ('manage', 'gotcha', 'purge'): LeafInputs(required=(("gotcha_ids", "input.manage.gotcha.purge.gotcha_ids"),)),
    ('manage', 'harness', 'reconcile'): LeafInputs(),
    ('manage', 'projects', 'initialize'): LeafInputs(),
    ('manage', 'intake', 'register'): LeafInputs(required=(("role", "input.manage.intake.register.role"), ("scope_kind", "input.manage.intake.register.scope_kind"),
        ("scope_name", "input.manage.intake.register.scope_name"), ("location", "input.manage.intake.register.location"), ("schema_contract", "input.manage.intake.register.schema_contract")),
        optional=(("publication_posture", "input.manage.intake.register.publication_posture"), ("lineage_store_id", "input.manage.intake.register.lineage_store_id"))),
    ('manage', 'intake', 'stage'): LeafInputs(required=(("store_id", "input.manage.intake.stage.store_id"), ("source_id", "input.manage.intake.stage.source_id"),
        ("path", "input.manage.intake.stage.path"), ("request_id", "intake.field.request_id")),
        optional=(("object_key", "input.manage.intake.stage.object_key"),
        ("frame_manifest_path", "intake.field.frame_manifest_path"))),
    ('manage', 'intake', 'admit'): LeafInputs(required=(("from_store_id", "input.manage.intake.admit.from_store_id"), ("to_store_id", "input.manage.intake.admit.to_store_id"),
        ("object_key", "input.manage.intake.admit.object_key"), ("generation", "input.manage.intake.admit.generation"),
        ("verification_id", "input.manage.intake.admit.verification_id"), ("request_id", "intake.field.request_id"))),
    ('manage', 'intake', 'reconcile'): LeafInputs(required=(("store_id", "input.manage.intake.reconcile.store_id"),)),
    ('manage', 'kaizen_session', 'mutate'): LeafInputs(required=(("by_session_id", "input.manage.kaizen_session.mutate.by_session_id"),),
        optional=(("change_state", "input.manage.kaizen_session.mutate.change_state"), ("change_rating", "input.manage.kaizen_session.mutate.change_rating"))),
    ('manage', 'model', 'register'): LeafInputs(optional=(("action", "input.manage.model.register.action"), *_MODEL,
        ("base_url", "input.manage.model.register.base_url"), ("lanes", "input.manage.model.register.lanes"),
        ("model", "input.manage.model.register.model"), ("priority", "input.manage.model.register.priority"),
        ("node_id", "input.manage.model.register.node_id"), ("summary", "input.manage.model.register.summary"))),
    ('manage', 'model', 'probe'): LeafInputs(),
    ('manage', 'model', 'purge'): LeafInputs(),
    ('manage', 'model', 'reconcile'): LeafInputs(optional=(("action", "input.manage.model.reconcile.action"), *_MODEL)),
    ('manage', 'profile', 'create'): LeafInputs(optional=(*_PROFILE,)),
    ('manage', 'profile', 'revise'): LeafInputs(optional=(*_PROFILE,)),
    ('manage', 'profile', 'select'): LeafInputs(optional=(*_PROFILE,)),
    ('manage', 'provider_session', 'register'): LeafInputs(required=(("source_path", "input.manage.provider_session.register.source_path"),
        ("provider", "input.manage.provider_session.register.provider")),
        optional=(("group_id", "input.manage.provider_session.register.group_id"),)),
    ('manage', 'provider_session', 'group'): LeafInputs(required=(
        ("campaign_path", "input.manage.provider_session.group.campaign_path"),
        ("title", "input.manage.provider_session.group.title"),
        ("evidence_ref", "input.manage.provider_session.group.evidence_ref"),
        ("members", "input.manage.provider_session.group.members")),
        optional=(("apply", "input.manage.provider_session.group.apply"),)),
    ('manage', 'provider_session', 'reconcile'): LeafInputs(optional=(("by_session_id", "input.manage.provider_session.reconcile.by_session_id"),
        ("all", "input.manage.provider_session.reconcile.all"), ("provider", "input.manage.provider_session.reconcile.provider"))),
    ('manage', 'provider_session', 'separate'): LeafInputs(optional=(
        ("apply", "input.manage.provider_session.separate.apply"),
        ("preview_digest", "input.manage.provider_session.separate.preview_digest"))),
    ('manage', 'runtime', 'start'): LeafInputs(optional=(*_RUNTIME,)),
    ('manage', 'runtime', 'stop'): LeafInputs(optional=(*_RUNTIME,)),
    ('manage', 'runtime', 'reconcile'): LeafInputs(optional=(*_RUNTIME,)),
    ('manage', 'skills', 'register'): LeafInputs(optional=(*_SKILL,)),
    ('manage', 'skills', 'rebuild'): LeafInputs(optional=(*_SKILL,)),
    ('manage', 'skills', 'reconcile'): LeafInputs(optional=(("action", "input.manage.skills.reconcile.action"), ("store_root", "field.skill.store_root"),
        ("host", "input.manage.skills.reconcile.host"), ("confirm_plan", "field.skill.confirm_plan"))),
    ('manage', 'vector', 'rebuild'): LeafInputs(optional=(("model_revision", "input.manage.vector.rebuild.model_revision"), ("confirm_projection", "input.manage.vector.rebuild.confirm_projection"),
        ("lease_token", "input.manage.vector.rebuild.lease_token"), ("batch_size", "input.manage.vector.rebuild.batch_size"), ("path", "input.manage.vector.rebuild.path"),
        ("max_files", "input.manage.vector.rebuild.max_files"), ("workspace_root", "input.manage.vector.rebuild.workspace_root"), ("dev_root", "input.manage.vector.rebuild.dev_root"))),
    ('manage', 'vector', 'activate'): LeafInputs(optional=(("reranker_revision", "input.manage.vector.activate.reranker_revision"), ("workspace_root", "input.manage.vector.activate.workspace_root"),
        ("dev_root", "input.manage.vector.activate.dev_root"))),
    ('manage', 'vector', 'reconcile'): LeafInputs(),
    ('manage', 'vector', 'prune'): LeafInputs(required=(("profile_id", "input.manage.vector.prune.profile_id"),)),
    ('manage', 'workflow', 'register'): LeafInputs(required=(("path", "field.path.help"),), optional=(("summary", "input.manage.workflow.register.summary"),
        ("body", "input.manage.workflow.register.body"), ("task_id", "input.manage.workflow.register.task_id"))),
    ('manage', 'workflow', 'reconcile'): LeafInputs(optional=(_ENDPOINT, _PROBE_TIMEOUT)),
}


for _noun in ("rules", "definitions"):
    for _verb, _fields in {
        "hash": ("request_id", "application", "recovery", "repair"),
        "create": ("request_id", "target", "item", "path", "document", "application"),
        "edit": ("request_id", "target", "item", "path", "document", "assignments", "documents", "application",
                 "retire_archive_id", "conversion_archive_id", "dispositions", "migration"),
        "sync": ("request_id", "source_path", "path", "document", "first_order", "application", "published_snapshot",
                   "preserve_stored_instructions", "convert_archive_id", "migrate_sources"),
    }.items():
        if _noun == "definitions":
            _fields = tuple(name for name in _fields if name not in {
                "preserve_stored_instructions", "convert_archive_id", "retire_archive_id",
                "conversion_archive_id", "dispositions", "migration"})
        LEAF_INPUTS[("manage", _noun, _verb)] = LeafInputs(
            required=(("request_id", "rules.field.request_id"),),
            optional=tuple((name, "rules.field." + name) for name in _fields if name != "request_id"),
            modes=f"help.input.manage.{_noun}.{_verb}")
