"""Six verbs for individual rule/definition drafts and exact approved publication."""

from pathlib import Path

from kaizen_components.doctrine.item_authoring import create_item, edit_item
from kaizen_components.doctrine.item_integrity import check_items
from kaizen_components.doctrine.item_sync import sync_file
from kaizen_components.doctrine.item_layout import change_layout
from kaizen_components.doctrine.item_queries import return_document, return_item, search_items
from kaizen_components.doctrine.publication_engine import apply_publication, promote_publication, restore_publication, stage_publication
from kaizen_components.doctrine.publication_maintenance import maintain_publication
from kaizen_components.savmi.catalogue import word
from kaizen_components.manage.rule_context import command_context
from kaizen_components.manage.rule_context import deny
from kaizen_components.manage.rule_context import destination
from kaizen_components.paths import shown_error
from kaizen_components.manage.rule_context import exact_fields
from kaizen_components.savmi.request import _identifier
from kaizen_components.savmi.request import _limit
from kaizen_components.savmi.request import _payload


def _apply(payload, *, verb, noun, root, config):
    if "migration" in payload:
        exact_fields(payload, ("request_id", "migration"))
        if verb != "edit" or noun != "rules" or config.scope != "project":
            deny("migration")
        from kaizen_components.doctrine.publication_cutover import apply_cutover

        return apply_cutover(payload["migration"], request_id=payload["request_id"], root=root, config=config)
    if "retire_archive_id" in payload:
        exact_fields(payload, ("request_id", "retire_archive_id", "conversion_archive_id", "dispositions"))
        if verb != "edit" or noun != "rules" or config.scope != "machine":
            deny("archive_scope")
        from kaizen_components.doctrine.instruction_retirement import retire_instructions
        from kaizen_components.paths import USER_ROOT

        return retire_instructions(request_id=payload["request_id"], archive_id=payload["retire_archive_id"],
            conversion_archive_id=payload["conversion_archive_id"], dispositions=payload["dispositions"],
            installation_root=root, user_root=USER_ROOT)
    exact_fields(payload, ("request_id",), ("application", "recovery", "repair", "source_path"))
    request_id = payload["request_id"]
    if not isinstance(request_id, str) or not request_id.strip():
        deny("request")
    archived = {}
    if "source_path" in payload:
        if verb != "sync" or noun != "rules" or set(payload) != {"request_id", "source_path", "application"}:
            deny("design_sync")
        if not isinstance(payload["source_path"], str):
            deny("source")
        from kaizen_components.doctrine.design_sync import archive_design

        source = Path(payload["source_path"])
        archived = archive_design(source if source.is_absolute() else root / source,
            request_id=request_id + "/source", application=payload["application"], config=config, root=root)
    if "repair" in payload:
        if verb != "hash" or set(payload) != {"request_id", "repair"}:
            deny("repair")
        return maintain_publication(request_id=request_id, root=root, config=config, noun=noun, repair=payload["repair"])
    if "recovery" in payload:
        if verb != "hash" or "application" in payload or payload["recovery"] not in ("resume", "restore"):
            deny("recovery")
        if payload["recovery"] == "restore":
            return restore_publication(request_id, root=root, config=config)
        stage_publication(request_id, root=root, config=config)
        return promote_publication(request_id, root=root, config=config)
    if "application" not in payload:
        deny("application")
    try:
        return apply_publication(payload["application"], request_id=request_id, root=root, config=config, noun=noun) | archived
    except OSError as error:
        deny("io", request_id=request_id, error=shown_error(error))


def _write(payload, *, verb, kind, root, config):
    if verb == "sync":
        exact_fields(payload, ("request_id", "source_path", "path", "document"), ("first_order",))
        if not isinstance(payload["source_path"], str):
            deny("source")
        source = Path(payload["source_path"])
        if not source.is_absolute():
            source = root / source
        if not source.is_file():
            deny("source")
        if source.suffix.casefold() in (".html", ".htm"):
            deny("design_sync")
        result = sync_file(source_path=source, request_id=payload["request_id"], root=root, config=config,
                             kind=kind, first_order=payload.get("first_order", 1), **destination(payload))
        return result | {"sync_workflow": word("rules.sync_workflow")}
    target = payload.get("target")
    if target in ("number", "order", "move") and verb == "edit":
        exact_fields(payload, ("target", "request_id", "assignments", "documents"))
        return change_layout({key: payload[key] for key in ("request_id", "assignments")}, mode=target,
                             kind=kind, documents=payload["documents"], root=root, config=config)
    if target != "item":
        deny("target")
    exact_fields(payload, ("target", "request_id", "path", "document", "item"))
    if type(payload["item"]) is not dict or "request_id" in payload["item"]:
        deny("item")
    writer = create_item if verb == "create" else edit_item
    return writer(payload["item"] | {"request_id": payload["request_id"]}, kind=kind,
                  root=root, config=config, **destination(payload))


def _execute(leaf, verb, options):
    noun = leaf.area
    root, config = command_context(options, noun)
    kind = "rule" if noun == "rules" else "definition"
    common = {"namespace_id": config.namespace_id, "kind": kind, "scope": config.scope,
              "state": options.get("--state", "published")}
    if verb == "search":
        return search_items(**common, query=options.get("--query"), identifier=options.get("--id"),
            document_id=options.get("--document_id"), case_sensitive=options.get("--case_sensitive", False),
            path=options.get("--file"), category=options.get("--category"), limit=_limit(options) or 20,
            similar_to=options.get("--similar_to"), min_percent=config.comparison_min_percent,
            min_words=config.comparison_min_words)
    if verb == "return":
        if options.get("--document_id") and not options.get("--id"):
            return return_document(namespace_id=config.namespace_id, kind=kind, document_id=options["--document_id"],
                                   scope=config.scope, state=common["state"])
        identifier = _identifier(leaf, options)
        if identifier.startswith("source_archive_"):
            if "--state" in options or "--document_id" in options:
                deny("archive_scope")
            from kaizen_components.doctrine.source_archives import return_archive

            return return_archive(identifier, scope=config.scope, noun=noun, namespace_id=config.namespace_id)
        return return_item(**common, identifier=identifier, document_id=options.get("--document_id"))
    if verb == "hash" and not options.get("--apply"):
        if "--input_json" in options:
            deny("apply_required")
        return check_items(**common, root=root, config=config)
    payload = _payload(options)
    if verb == "sync" and "migrate_sources" in payload:
        exact_fields(payload, ("request_id", "migrate_sources"))
        if config.scope != "project" or options.get("--apply"):
            deny("snapshot")
        from kaizen_components.doctrine.source_migration import prepare_source_migration

        return prepare_source_migration(request_id=payload["request_id"], declarations=payload["migrate_sources"],
                                        root=root, config=config, noun=noun)
    if verb == "sync" and "convert_archive_id" in payload:
        exact_fields(payload, ("request_id", "convert_archive_id"))
        if noun != "rules" or config.scope != "machine" or options.get("--apply"):
            deny("archive_scope")
        from kaizen_components.doctrine.instruction_candidates import prepare_instruction_candidates

        return prepare_instruction_candidates(archive_id=payload["convert_archive_id"], request_id=payload["request_id"])
    if verb == "sync" and "preserve_stored_instructions" in payload:
        exact_fields(payload, ("request_id", "preserve_stored_instructions"))
        if noun != "rules" or config.scope != "machine" or payload["preserve_stored_instructions"] is not True or options.get("--apply"):
            deny("archive_scope")
        from kaizen_components.doctrine.instruction_preservation import preserve_instructions
        from kaizen_components.paths import USER_ROOT

        return preserve_instructions(request_id=payload["request_id"], installation_root=root, user_root=USER_ROOT)
    if verb == "sync" and set(payload) == {"request_id", "path"}:
        if noun != "rules" or config.scope != "project" or options.get("--apply"):
            deny("source_sync")
        from kaizen_components.doctrine.source_sync import sync_source

        return sync_source(request_id=payload["request_id"], path=payload["path"], root=root, config=config, noun=noun)
    if verb == "sync" and "published_snapshot" in payload:
        exact_fields(payload, ("request_id", "published_snapshot"))
        if payload["published_snapshot"] is not True or options.get("--apply"):
            deny("snapshot")
        from kaizen_components.doctrine.published_import import import_published_sources

        return import_published_sources(request_id=payload["request_id"], root=root, config=config, noun=noun)
    if options.get("--apply"):
        if "--state" in options:
            deny("apply_state")
        return _apply(payload, verb=verb, noun=noun, root=root, config=config)
    result = _write(payload, verb=verb, kind=kind, root=root, config=config)
    result["disclosure"] = maintain_publication(request_id=payload["request_id"] + "/disclosure",
                                                root=root, config=config, noun=noun)
    return result


def execute(leaf, verb, options):
    try:
        from kaizen_components.project_selection import KAIZEN, SELECTION

        if leaf.area == "rules" and options.get("--scope") == "machine" and SELECTION.kind != KAIZEN:
            from kaizen_components.denials import KaizenDenied

            raise KaizenDenied("DENIED_RULES_MACHINE_SCOPE_PROJECT", {
                "reason": word("rules.reason.machine_project"),
                "required_action": word("rules.required_action_machine_project"),
            }, exit_code=2)
        return _execute(leaf, verb, options)
    except OSError as error:
        deny("io", error=shown_error(error))
