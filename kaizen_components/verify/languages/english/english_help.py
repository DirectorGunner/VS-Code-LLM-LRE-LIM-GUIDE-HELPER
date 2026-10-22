# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"messages"}
"""English sentences the help renderer, the parser and the runner say in their own voice for the verify family: headings, usage lines, denial sentences, prompts, remedies and the other words no selector, field, effect or example file carries."""

from __future__ import annotations

PACK: dict[str, str] = {
    "identifier.delegation_result": "RESULT_PACKET_ID",
    "help.leaf.verify.delegation.check": (
        "Start with the result packet ID returned by adapt delegation accept:\n"
        "    kaizen.py verify delegation check --id RESULT_PACKET_ID --output_json\n"
        "The verdict is passed, failed, or needs_review. Missing evidence, required checks, or parent review needs review; failed checks or damaged identities fail. Read the verdict and findings, not just status. The check reads existing evidence and does not run tests.\n\n"
        "Before preparing the request, name its required checks in request.json:\n"
        "    \"payload_json\": {\"verification\": {\"required_checks\": [\"unit_tests\"]}}\n"
        "A request without that saved checklist cannot pass. Use a new request when the agreed checklist changes.\n\n"
        "Record review evidence:\n"
        "1. Run the named checks with the applicable verification tools. Note the repository path and sha256 of each reviewed output and evidence file.\n"
        "2. Copy this command's binding object into the review object. It pins the request, result, selected plan/task IDs, and specification manifest. Keep those identities unchanged.\n"
        "3. Add outputs, checks, scope_review, and requirements_review to that object:\n"
        "    \"outputs\": [{\"path\": \"OUTPUT_PATH\", \"sha256\": \"OUTPUT_SHA256\"}],\n"
        "    \"checks\": [{\"name\": \"unit_tests\", \"outcome\": \"passed\",\n"
        "                \"evidence\": [{\"path\": \"TEST_OUTPUT_PATH\", \"sha256\": \"TEST_SHA256\"}]}],\n"
        "    \"scope_review\": \"passed\",\n"
        "    \"requirements_review\": \"passed\"\n"
        "Outcomes: passed, failed, skipped, not_run. Each required check needs passing, hash-checked evidence. Use an empty outputs list only when the entire output is in the result packet. Include all selected plan/task IDs, including program members. Parent review judges meaning and the completeness of the output list.\n"
        "4. Put the object in review.json's review field alongside summary, conclusion, and any findings/remedies, then record it:\n"
        "    kaizen.py verify delegation record --input_json review.json\n"
        "Use VERIFIED_ACCEPTABLE for a passing review, VERIFICATION_FAILED for failure, or NEEDS_HUMAN_DECISION for incomplete review. A positive structured review is refused until its checks pass.\n"
        "5. Run this check again. The newest review applies by default, including a newer negative review. To examine a particular receipt, pass --input_json selection.json containing {\"verification_id\": \"qv_...\"}.\n\n"
        "Changed evidence or output bytes invalidate the review. Later plan changes do not rewrite its pinned assignment. Semantic correctness remains the parent's decision.\n"
        "Review fields: kaizen.py verify delegation record --help."
    ),
    "identifier.audit_run": "<audit-run-id>",
    "identifier.test_identity": "<test-identity>",
    "identifier.learned": "ld_...",
    "delegation.check.summary": "{result_id}: {verdict}",
    'runtime.verify.records.delegation_artifact_integrity': 'restore the cited file bytes, or cite the file '
                                                         'again by path and submit a new review',
 'runtime.verify.records.delegation_binding_action': 'run {command_verify_delegation_check} for the result and '
                                                     'copy its exact binding into the review',
 'runtime.verify.records.delegation_check_evidence': "cite hash-checked evidence for the required check's outcome",
 'runtime.verify.records.delegation_check_failed': 'resolve the failed check and submit a new review with fresh '
                                                   'evidence',
 'runtime.verify.records.delegation_check_incomplete': 'perform the skipped or unrun check and record its outcome '
                                                       'and evidence',
 'runtime.verify.records.delegation_check_missing': 'perform the named required check and record its outcome and '
                                                    'evidence',
 'runtime.verify.records.delegation_checklist_action': 'supply verification.required_checks as a nonempty list of '
                                                       'unique nonblank check names',
 'runtime.verify.records.delegation_checklist_invalid': 'prepare a request with a valid nonempty '
                                                        'verification.required_checks list',
 'runtime.verify.records.delegation_checklist_missing': 'prepare a request declaring verification.required_checks '
                                                        'before seeking automatic verification',
 'runtime.verify.records.delegation_evidence_action': 'cite each output and evidence file by its '
                                                      'repository path with the sha256 it has now',
 'runtime.verify.records.delegation_not_passed': 'record a negative or incomplete conclusion until every required '
                                                 'check and parent review passes',
 'runtime.verify.records.delegation_packet_integrity': "restore the packet's verified recorded bytes before "
                                                       'relying on it',
 'runtime.verify.records.delegation_proof_failed': 'resolve the negative proof conclusion and record a new review',
 'runtime.verify.records.delegation_proof_findings': 'resolve the recorded proof findings before a passing '
                                                     'advisory result',
 'runtime.verify.records.delegation_proof_incomplete': 'record an acceptance conclusion only after the review and '
                                                       'required checks pass',
 'runtime.verify.records.delegation_proof_integrity': "restore the selected proof's exact recorded content before "
                                                      'relying on its conclusion',
 'runtime.verify.records.delegation_proof_missing': 'record a delegation review with '
                                                    '{command_verify_delegation_record} using the returned '
                                                    'binding',
 'runtime.verify.records.delegation_request_link': "restore the result's exact original request and matching "
                                                   'target before review',
 'runtime.verify.records.delegation_result_required': 'name a result packet on {flag_id}; return its original '
                                                      'request to find linked results',
 'runtime.verify.records.delegation_review_action': 'supply a format 1 delegation-review with exact binding '
                                                    'fields, file references, and declared outcomes',
 'runtime.verify.records.delegation_review_binding': 'record a review covering this exact request, result, source '
                                                     'manifest, and selected plans and tasks',
 'runtime.verify.records.delegation_review_failed': 'resolve the failed parent review and record a new review of '
                                                    'the corrected result',
 'runtime.verify.records.delegation_review_incomplete': 'complete the parent scope and requirements reviews '
                                                        'before recording acceptance',
 'runtime.verify.records.delegation_review_invalid': 'record a well-formed format 1 delegation-review for this '
                                                     'result',
 'runtime.verify.records.delegation_source_integrity': 'restore the exact pinned revisions and managed '
                                                       'specification bytes; do not substitute current sources',
 'runtime.verify.records.delegation_sources_unverified': 'prepare a new request with validated specification '
                                                         'sources before automatic verification',
 'runtime.verify.records.learned_existing': 'use the existing LEARNED for this LEARNING',
 'runtime.verify.records.learning_promoted': 'LEARNING being promoted',
'runtime.verify.area.unavailable': 'this area is being developed; no invocation is served until the feature is '
                                    'designed',
 'runtime.verify.audit.id_required': 'resubmit with {flag_id} <audit run id>; `kaizen.py '
                                     '{command_verify_audit_search}` names the recorded runs',
 'runtime.verify.audit.path_paths': 'send path for one file or directory, or paths for several, not both',
 'runtime.verify.audit.relocations_path': 'relocations reconcile the recorded codebase lint, which a check of '
                                          'path or paths does not touch; drop path and paths to lint the '
                                          'codebase, or drop relocations',
 'runtime.verify.audit.relocations_shape': 'list each file or directory moved since the last recorded lint as '
                                           '"old=new", or pass an empty list',
 'runtime.verify.audit.tokens_path': '`{flag_tokens}` extends a check of one path, and a check with no path '
                                     'always counts tokens; name path in the {flag_input_json} payload, or drop '
                                     'the flag',
 'runtime.verify.configuration.history': 'run `kaizen.py {command_manage_configuration_sync}` to record the '
                                         'current values; the file is already in effect, only its history is '
                                         'behind',
 'runtime.verify.configuration.missing': 'restore {filename}; every bounded operation refuses while it is absent',
 'runtime.verify.test.id_required': 'resubmit with {flag_id} <registry identity>',
 'runtime.verify.test.target_required': 'name a lane, registry identity, declared subject, or tests.<module> '
                                        'target in {flag_input_json}',
 'runtime.verify.test.target_targets': 'send target for one test target, or targets for several, not both, and no '
                                       'blank entry',
 'runtime.verify.test.target_unknown': 'run `{command_verify_test_search}` and resubmit a registered target'
}
