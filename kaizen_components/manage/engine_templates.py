"""Template diagnostics and reviewed catalog activation for the Reprose CLI."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from kaizen_components.language_text import word, flag as display_flag, command as display_command

from kaizen_components.denials import KaizenDenied
from kaizen_components.denial_display import attach_denial
from kaizen_components.message_display import capture as owned_capture
from kaizen_components.paths import resolve_declared_path
from kaizen_components.reprose_engine import campaign_layout
from kaizen_components.reprose_engine.classification.bounded_regex import ClassificationError
from kaizen_components.reprose_engine.campaign.configuration import PipelineError

TEMPLATE_ACTIONS = ("--list_templates", "--validate_templates", "--explain_content",
                    "--preview_templates", "--activate_templates")


def dispatch(action: str, options: dict) -> dict[str, Any]:
    from kaizen_components.reprose_engine.classification.catalog import load_catalog
    from kaizen_components.reprose_engine.classification.fixtures import validate_fixtures

    try:
        catalog = None if options.get("--catalog_sha256") else load_catalog()
        if action == "--list_templates":
            # The engine service admits --catalog_sha256 only beside --preview_templates or --activate_templates.
            assert catalog is not None
            return {"status": "OK", "profile": catalog.profile, "profiles": dict(catalog.profiles),
                    "catalog_sha256": catalog.digest, "pattern_count": len(catalog.patterns),
                    "authoring_policies": [{key: policy[key] for key in ("id", "revision", "description", "file")}
                                           for policy in catalog.authoring],
                    "presentations": list(catalog.presentations),
                    "templates": [{key: rule[key] for key in ("id", "revision", "description", "file")}
                                  for rule in catalog.rules]}
        if action == "--validate_templates":
            assert catalog is not None
            result = validate_fixtures(catalog)
            if result["failures"]:
                raise KaizenDenied("DENIED_CONTENT_FIXTURES", {**result,
                    "required_action": word('engine.templates.fixture_action', flag_validate_templates=display_flag('--validate_templates'))}, exit_code=2)
            return {"status": "OK", **result}
        config = campaign_layout.config_for(resolve_declared_path(str(options[action]), field=action)).resolve(strict=True)
        if options.get("--catalog_sha256"):
            from kaizen_components.reprose_engine.classification.snapshots import retained_catalog

            catalog = retained_catalog(config, str(options["--catalog_sha256"]))
        assert catalog is not None
        baseline = options.get("--baseline_report")
        baseline = resolve_declared_path(str(baseline), field="--baseline_report") if baseline else None
        if action == "--explain_content":
            from kaizen_components.reprose_engine.campaign import configuration, submission
            from kaizen_components.reprose_engine.classification.evidence import explain
            from kaizen_components.reprose_engine.classification.ownership import source_view
            from kaizen_components.reprose_engine.markdown.document_api import parse_document
            from kaizen_components.reprose_engine.verification.mojibake_repair import repair_bytes

            if not options.get("--rel"):
                raise ClassificationError(word('engine.templates.rel_required', flag_explain_content=display_flag('--explain_content'), flag_rel=display_flag('--rel')))
            campaign = configuration.load_campaign_for_replay(config)
            rel = configuration._normalise_rel(str(options["--rel"]), campaign.skill)
            if rel not in configuration._manifest_rel_set(campaign):
                raise ClassificationError(word('engine.templates.rel_invalid', flag_rel=display_flag('--rel')))
            raw, _ = repair_bytes(submission._source_path(campaign, rel).read_bytes())
            with source_view(explain_review=True):
                document = parse_document(raw, rel, catalog=campaign.content_catalog)
            return {"status": "OK", "authority": word('engine.templates.authority'), "campaign": str(config),
                    **explain(document, campaign.content_catalog)}
        if action == "--preview_templates":
            from kaizen_components.reprose_engine.classification.comparison import preview

            result = preview(config, baseline=baseline, selected=catalog)
            result.pop("_ownership")
            result.pop("_catalog")
            suffix = word('engine.templates.baseline_suffix', baseline=baseline, flag_baseline_report=display_flag('--baseline_report')) if baseline else ""
            if options.get("--catalog_sha256"):
                suffix += word('engine.templates.catalogue_suffix', digest=catalog.digest, flag_catalog_sha256=display_flag('--catalog_sha256'))
            result["next_command"] = (
                word('engine.templates.activate_command', config=config, preview_sha256=result["preview_sha256"], suffix=suffix, flag_activate_templates=display_flag('--activate_templates'), flag_preview_sha256=display_flag('--preview_sha256'), flag_output_json=display_flag('--output_json'), command=display_command('manage', 'engines', 'reprose'))
                if result["complete"] else word('engine.templates.preview_retry', flag_preview_templates=display_flag('--preview_templates'))
            )
            return result
        from kaizen_components.reprose_engine.classification.activation import activate

        if not options.get("--preview_sha256"):
            raise ClassificationError(word('engine.templates.preview_required', flag_activate_templates=display_flag('--activate_templates'), flag_preview_sha256=display_flag('--preview_sha256')))
        return activate(config, str(options["--preview_sha256"]), baseline=baseline, selected=catalog)
    except (OSError, ValueError, PipelineError) as exc:
        message = owned_capture(exc, conversion="s")
        raise attach_denial(KaizenDenied("DENIED_CONTENT_TEMPLATES", {
            "message": message.canonical,
            "required_action": word('engine.templates.resolve_action', flag_validate_templates=display_flag('--validate_templates'), flag_preview_templates=display_flag('--preview_templates')),
        }, exit_code=2), message=message) from exc
