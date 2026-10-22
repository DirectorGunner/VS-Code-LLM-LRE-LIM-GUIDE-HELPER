# kaizen.py verify delegation check

[Area index and available verbs](CLI_VERIFY_delegation.md).

Checks one delegation result packet: whether its sources are intact, its evidence hashes match, its required checks passed and a parent review is recorded, answering passed, failed or needs_review. The verdict is advisory, and the check runs no tests. Use after a worker's result is accepted and reviewed, before completing the delegated tasks.

Start with the result packet ID returned by adapt delegation accept:
    kaizen.py verify delegation check --id RESULT_PACKET_ID --output_json
The verdict is passed, failed, or needs_review. Missing evidence, required checks, or parent review needs review; failed checks or damaged identities fail. Read the verdict and findings, not just status. The check reads existing evidence and does not run tests.

Before preparing the request, name its required checks in request.json:
    "payload_json": {"verification": {"required_checks": ["unit_tests"]}}
A request without that saved checklist cannot pass. Use a new request when the agreed checklist changes.

Record review evidence:
1. Run the named checks with the applicable verification tools. Note the repository path and sha256 of each reviewed output and evidence file.
2. Copy this command's binding object into the review object. It pins the request, result, selected plan/task IDs, and specification manifest. Keep those identities unchanged.
3. Add outputs, checks, scope_review, and requirements_review to that object:
    "outputs": [{"path": "OUTPUT_PATH", "sha256": "OUTPUT_SHA256"}],
    "checks": [{"name": "unit_tests", "outcome": "passed",
                "evidence": [{"path": "TEST_OUTPUT_PATH", "sha256": "TEST_SHA256"}]}],
    "scope_review": "passed",
    "requirements_review": "passed"
Outcomes: passed, failed, skipped, not_run. Each required check needs passing, hash-checked evidence. Use an empty outputs list only when the entire output is in the result packet. Include all selected plan/task IDs, including program members. Parent review judges meaning and the completeness of the output list.
4. Put the object in review.json's review field alongside summary, conclusion, and any findings/remedies, then record it:
    kaizen.py verify delegation record --input_json review.json
Use VERIFIED_ACCEPTABLE for a passing review, VERIFICATION_FAILED for failure, or NEEDS_HUMAN_DECISION for incomplete review. A positive structured review is refused until its checks pass.
5. Run this check again. The newest review applies by default, including a newer negative review. To examine a particular receipt, pass --input_json selection.json containing {"verification_id": "qv_..."}.

Changed evidence or output bytes invalidate the review. Later plan changes do not rewrite its pinned assignment. Semantic correctness remains the parent's decision.
Review fields: kaizen.py verify delegation record --help.

Usage: `kaizen.py verify delegation check [flags]`

| Argument | Requires | Meaning |
| --- | --- | --- |
| `--output_json` | flag | emit exactly one machine-readable JSON document on stdout |
| `--id` | flag | ID of the record to read or change |
| `--input_json` | flag | strict UTF-8 JSON file for structured input (no public inline JSON) |
| `verification_id` | optional field | check this exact receipt; when omitted, check the newest delegation-review receipt for the result |

Example: `kaizen.py verify delegation check --id RESULT_PACKET_ID --output_json`
