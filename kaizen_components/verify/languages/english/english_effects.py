# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"messages"}
"""English effect sentences of the verify family that override the default store effect."""

from __future__ import annotations

# Effect overrides.
PACK: dict[str, str] = {
    "effect.audit.lint": "check code files against the declared bounds; with no path, record the run, every finding on it, and the code inventory it measured; past the finding threshold or on `--report`, also write the answer to a report file in its own allocated work directory under work/",
    "effect.audit.contract_lint": "check prose for filler, hedging, and near-duplicate sentences; past the finding threshold or on `--report`, write the answer to a report file in its own allocated work directory under work/, and write nothing otherwise",
    "effect.audit.pii_scan": "scan text for secrets and personal data and record the scan, carrying hashed spans and never the text; the scan is advisory, and the regex redaction gate stays the only PII check that refuses a write; past the finding threshold or on `--report`, also write the answer to a report file in its own allocated work directory under work/",
    'effect.evidence.receipt': 'append a domain-specific evidence receipt',
}
