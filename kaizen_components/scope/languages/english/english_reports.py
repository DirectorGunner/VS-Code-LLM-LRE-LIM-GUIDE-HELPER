# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"messages"}
"""English question report labels, pagination prompts and summaries for Scope."""

PACK = {
    "unanswered.heading": "Unanswered questions",
    "unanswered.question": "Question {number}: {id}",
    "unanswered.parent": "Parent record: {record_id}",
    "unanswered.asked": "Originally asked: {created_at}",
    "unanswered.observed": "Observed at: {observed_at}",
    "unanswered.source": "Source data root: {source_data_root}",
    "unanswered.empty": "No unanswered questions.",
    "unanswered.prompt": "-- {shown}/{count} -- Enter/{next_token} next, {exit_token}/Ctrl+C exit: ",
    "unanswered.summary": "Shown {shown} of {count} unanswered questions.",
    "unanswered.report_count": "Questions: {count}; requested maximum: {requested_count}",
    "unanswered.order": "Order: {order}",
    "unanswered.saved": "Saved {count} unanswered questions to {path}",
}
