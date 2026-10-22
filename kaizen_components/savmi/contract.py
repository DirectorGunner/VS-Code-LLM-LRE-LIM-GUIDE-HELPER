"""Pure SAVMI contract assembly and public command vocabulary.

Family components declare each noun's verbs, arguments, and catalogue metadata.
Importing the contract performs no filesystem, environment, database, or handler access.
"""

from __future__ import annotations

from dataclasses import dataclass

from kaizen_components.savmi.leaf_inputs import LEAF_INPUTS
from kaizen_components.savmi.surface import Command
from kaizen_components.scope.surface import SCOPE
from kaizen_components.adapt.surface import ADAPT
from kaizen_components.verify.surface import VERIFY
from kaizen_components.manage.surface import MANAGE, HARNESS_STATUS_SECTION_FLAGS
from kaizen_components.improve.surface import IMPROVE


FAMILIES: tuple[str, ...] = ("scope", "adapt", "verify", "manage", "improve")


# Shared argument vocabulary: each leaf declares the filters and inputs its handler consumes.
# --query selects search text; --status filters state; --limit caps rows or has a leaf-specific
# effect meaning; --match is admitted only where the leaf supports it.
GLOBAL_BOOL_FLAGS = ("--output_json",)





# Flags that take no value. Every flag outside these and PAIR_FLAGS requires exactly one value.
BOOLEAN_FLAGS = frozenset(GLOBAL_BOOL_FLAGS + HARNESS_STATUS_SECTION_FLAGS
                          + ("--help", "--drift", "--total",
                             "--timeline", "--reprose", "--model", "--database",
                             "--tokens", "--report",
                             "--list_campaigns", "--background", "--dry_run",
                             "--list_templates", "--validate_templates",
                             "--case_sensitive", "--apply", "--regenerate", "--abandoned_work", "--check",
                             "--projects",
                             "--generate",
                             "--permids"))


# Flags that take exactly two values, the two tokens that follow the flag.
PAIR_FLAGS = frozenset({"--rename_campaign", "--outputfile"})


# Flags that may repeat. Every other flag denies DENIED_DUPLICATE_FLAG on a second occurrence.
REPEATABLE_FLAGS = frozenset({"--set"})


_READ_VERBS = ("search", "return")


# Disabled nouns publish only global flags, no effect, and under-development help.
# Every invocation answers the typed denial before reaching a handler. Availability is keyed
# by family and noun because the same noun name can have an independent role in another family.
UNDER_DEVELOPMENT_NOUNS: frozenset[tuple[str, str]] = frozenset({
    ("scope", "skill"),
    ("adapt", "source"),
    ("verify", "source"),
    ("manage", "intake"),
    ("improve", "anti_pattern"),
    ("improve", "irl"),
})


# An area's purpose line uses area.<family>.<area>.purpose when the language pack declares it;
# an area without that key renders its verbs alone.
@dataclass(frozen=True)
class Leaf:
    family: str
    area: str
    verb: str
    effect: str          # catalogue key of the declared effect; effect.none for reads
    flags: tuple[str, ...]
    example: str         # catalogue key of the example template
    identifier: str          # catalogue key of the identifier the example template shows
    remedy: str          # catalogue key of the resubmission remedy
    service: str         # runner service key


# Family -> noun -> explicit verb declarations. An absent verb creates no leaf.
# improve irl declares only reads, which remain denied until designed.
_SURFACE: dict[str, dict[str, dict]] = {
    "scope": SCOPE,
    "adapt": ADAPT,
    "verify": VERIFY,
    "manage": MANAGE,
    "improve": IMPROVE,
}


def _under_development_flags(family: str, area: str,
                             flags: tuple[str, ...]) -> tuple[str, ...]:
    """Under-development nouns admit only the global flags."""
    if (family, area) in UNDER_DEVELOPMENT_NOUNS:
        return GLOBAL_BOOL_FLAGS
    return flags


# --input_json and --set are mutually exclusive per invocation. An active leaf with no
# payload fields admits neither; flag and field declarations must agree in both directions.
def _declared_payload_flags(family: str, area: str, verb: str,
                            flags: tuple[str, ...]) -> tuple[str, ...]:
    """Validate active leaves; disabled nouns publish no payload contract."""
    # Staged fields or arguments on a disabled noun must not break every CLI import.
    # Its final denial-only surface is enforced by the under-development transform.
    if (family, area) in UNDER_DEVELOPMENT_NOUNS:
        return flags
    declared = LEAF_INPUTS.get((family, area, verb))
    has_fields = declared is not None and bool(declared.required or declared.optional)
    has_payload = any(flag in flags for flag in ("--input_json", "--set"))
    if has_fields != has_payload:
        raise ValueError(f"Payload declaration mismatch: {family} {area} {verb}")
    return flags


# A noun declares its identifier shape under identifier.<area> where the pack supplies one,
# otherwise identifier.default. A leaf may declare a more specific example identifier.
def _example(flags: tuple[str, ...], command: Command, noun_identifier: str) -> tuple[str, str]:
    """Derive the ordinary example from arguments, applying explicit leaf metadata."""
    if "--query" in flags:
        example, identifier = "example.search", "identifier.none"
    elif "--input_json" in flags:
        example, identifier = (
            ("example.payload.identified", noun_identifier) if "--id" in flags
            else ("example.payload", "identifier.none")
        )
    elif "--id" in flags:
        example, identifier = "example.return", noun_identifier
    else:
        example, identifier = "example.bare", "identifier.none"
    return (command.example if command.example is not None else example,
            command.identifier if command.identifier is not None else identifier)


def _build_leaves() -> dict[tuple[str, str, str], Leaf]:
    leaves: dict[tuple[str, str, str], Leaf] = {}
    for family, areas in _SURFACE.items():
        for area, spec in areas.items():
            for verb, command in spec.items():
                if verb == "identifier":
                    continue
                flags = _declared_payload_flags(
                    family, area, verb, GLOBAL_BOOL_FLAGS + command.flags)
                flags = _under_development_flags(family, area, flags)
                example, identifier = _example(flags, command, spec["identifier"])
                read = verb in _READ_VERBS
                # Non-read verbs normally act on a store; computed reads declare effect.none.
                # For example, harness status derives an answer without writing the registry.
                effect = command.effect
                if effect is None:
                    effect = ("effect.none" if read or (family, area) in UNDER_DEVELOPMENT_NOUNS
                              else "effect.store")
                leaves[(family, area, verb)] = Leaf(
                    family=family, area=area, verb=verb, effect=effect,
                    flags=flags, example=example, identifier=identifier,
                    remedy="remedy.resubmit", service=family,
                )
    return leaves


LEAVES: dict[tuple[str, str, str], Leaf] = _build_leaves()

# --set is admitted only for scalar-only, all-string payloads. Integer, boolean, null, and array
# fields require --input_json; --set spares small string-only writes a file, never encodes structure.
# The public membership view derives from the leaves that declare the flag.
SET_ADMITTED_LEAVES: frozenset[tuple[str, str, str]] = frozenset(
    key for key, leaf in LEAVES.items() if "--set" in leaf.flags
)

AREAS: dict[str, tuple[str, ...]] = {
    family: tuple(sorted({area for (f, area, _v) in LEAVES if f == family}))
    for family in FAMILIES
}


def _build_verbs() -> dict[tuple[str, str], tuple[str, ...]]:
    verbs: dict[tuple[str, str], tuple[str, ...]] = {}
    for family in FAMILIES:
        for area in AREAS[family]:
            effect_order = tuple(
                v for (f, a, v) in LEAVES
                if f == family and a == area and v not in _READ_VERBS
            )
            # List only reads actually declared, so renderers never look up an absent leaf.
            read_order = tuple(verb for verb in _READ_VERBS if (family, area, verb) in LEAVES)
            verbs[(family, area)] = read_order + effect_order
    return verbs


VERBS: dict[tuple[str, str], tuple[str, ...]] = _build_verbs()


# Every identifier prefix a writer mints, one record type each, shown in root help so a caller
# can tell what an identifier names and detect a wrong identifier.
IDENTIFIER_PREFIXES: tuple[tuple[str, str], ...] = (
    ("a_", "id.artifact"), ("ab_", "id.ab_pair"), ("ann_", "id.annotation"), ("ap_", "id.anti_pattern"),
    ("apr_", "id.approval_request"), ("as_", "id.session"), ("aurule_", "id.authority_rule"),
    ("be_", "id.backend_endpoint"), ("ble_", "id.blocker_event"), ("bev_", "id.blocker_evaluation"), ("blk_", "id.blocker"),
    ("cas_", "id.claude_session"), ("cat_", "id.claude_attachment"), ("ccb_", "id.claude_compaction"),
    ("ce_", "id.coordination_event"), ("cfh_", "id.claude_file_history"), ("cfs_", "id.configuration_sync"),
    ("cqe_", "id.claude_queue_event"), ("crp_", "id.claude_record_part"),
    ("crr_", "id.content_reconciliation"), ("cs_", "id.store"), ("csa_", "id.claude_subagent"),
    ("csao_", "id.claude_subagent_output"), ("cso_", "id.content_store_object"),
    ("csr_", "id.claude_record"), ("cti_", "id.claude_token_iteration"), ("ctu_", "id.claude_token_usage"),
    ("ds_", "id.doctrine_sync"), ("g_", "id.goal"), ("gen_", "id.generative_run"),
    ("goal_", "id.session_goal"), ("got_", "id.gotcha"),
    ("gotr_", "id.gotcha_revision"), ("gr_", "id.goal_revision"), ("ima_", "id.import_attempt"),
    ("ip_", "id.improvement_proposal"), ("irlo_", "id.irl_observation"), ("irlp_", "id.irl_prediction"),
    ("l_", "id.learning"), ("ld_", "id.learned"),
    ("ldr_", "id.learned_revision"), ("lr_", "id.learning_revision"), ("me_", "id.model_execution"),
    ("mh_", "id.model_host"), ("model_", "id.model"), ("mp_", "id.mode_profile"),
    ("msg_", "id.session_message"), ("p_", "id.plan"), ("pick_", "id.program_checkpoint"),
    ("pii_", "id.pii_scan"),
    ("pqa_", "id.question"), ("pqh_", "id.question_history"), ("pr_", "id.plan_revision"),
    ("prg_", "id.program"), ("prgr_", "id.program_revision"), ("qe_", "id.lab_case"), ("qr_", "id.evidence_run"), ("qv_", "id.evidence_receipt"), ("r_", "id.report"),
    ("rd_", "id.remote_dispatch"), ("ret_", "id.retrospective"), ("rp_", "id.duplicate_report"),
    ("run_", "id.runtime_run"), ("s_", "id.source"), ("sa_", "id.session_attachment"),
    ("seg_", "id.message_segment"), ("skb_", "id.skill_binding"), ("skc_", "id.skill_context"),
    ("ske_", "id.skill_context_event"), ("sks_", "id.skill_context_sync"),
    ("sksf_", "id.skill_context_surface"), ("sp_", "id.packet"),
    ("t_", "id.task"), ("tr_", "id.task_revision"), ("turn_", "id.session_turn"),
    ("ui_", "id.user_instruction"), ("wf_", "id.resolved_workflow"), ("xas_", "id.codex_session"),
    ("xcc_", "id.codex_compaction"), ("xcm_", "id.codex_compaction_message"),
    ("xrp_", "id.codex_record_part"), ("xsa_", "id.codex_subagent"), ("xsp_", "id.codex_patch"),
    ("xsr_", "id.codex_record"), ("xst_", "id.codex_turn"), ("xtu_", "id.codex_token_usage"),
    ("xwq_", "id.codex_web_search"), ("xwr_", "id.codex_web_search_result"),
    ("xws_", "id.codex_world_state"),
)


# Leaves whose handler answers DENIED_DEFERRED_SURFACE before reading a body; help says so.
DEFERRED_LEAVES: frozenset[tuple[str, str, str]] = frozenset({
})
