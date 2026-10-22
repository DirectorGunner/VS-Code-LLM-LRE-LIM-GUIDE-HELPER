# `kaizen_components/reprose_engine/verification`

[Up: `kaizen_components/reprose_engine`](../reprose_engine.md) · [Codebase wiki](../../CODEBASE_WIKI.md)

Deterministic fidelity verification of one candidate rewrite against pristine source.

## Files

- `__init__.py`: Deterministic fidelity verification of one candidate rewrite against pristine source.
- `authoring_units.py`: Independently enforce complete-unit change and bounded unchanged-fragment policy.
- `call_context.py`: Distinguish explanatory parentheses from whitespace-separated invocations.
- `candidate_verification.py`: Run every deterministic gate over one candidate rewrite and return its single verdict.
- `content_ownership.py`: Authenticate template ownership independently of the supplied assignment object.
- `cpp_patterns.py`: Compiled patterns recognising C++ literals, operators, and flattened declaration syntax.
- `critical_tokens.py`: Collect the tokens a rewrite must preserve verbatim and report any that changed.
- `default_concepts.py`: Count default concepts with narrowly paired implicit-fallback evidence.
- `document_checks.py`: Check that a parsed document is intact and that it owns every span a submission claims.
- `doxygen_claims.py`: Claim Doxygen command operands and remainders so a rewrite cannot disturb them.
- `encoding_checks.py`: Report encoding damage, suspicious literals, and mojibake across a rewritten document.
- `filler_checks.py`: Report filler: shadow word runs, repeated phrase cycles, near repeats, and single typos.
- `finding_text.py`: Replaceable presentation text for prose punctuation findings.
- `markdown_fidelity.py`: Report malformed Markdown and multiline inline constructs a rewrite introduced or broke.
- `markdown_patterns.py`: Compiled patterns for Markdown structure, inline tokens, links and paths.
- `mojibake_repair.py`: Undo cp1252 misdecoding in source text, one line at a time.
- `owned_ranges.py`: Resolve which byte ranges Markdown structure owns and therefore forbids rewriting.
- `patch_identity.py`: Bind every submitted patch to the source span it claims, in the order the source defines.
- `policy_intake.py`: Coerce a verification policy and decode one exact patch submission into validated patches.
- `prelint.py`: Fail-closed pre-acceptance linter for one span rewrite.
- `prelint_command.py`: Lint one packet's span rewrites from the command line, or backtest the span prelint on a labeled set.
- `prose_findings.py`: Check every prose span and every logical prose unit a submission may have authored.
- `prose_forms.py`: Prose spellings whose protection their context decides: complete abbreviations, sentence joins read as qualified names, and spaced dashes.
- `prose_patterns.py`: Compiled patterns describing sentence starters, clause joins, and technical qualifier cues.
- `prose_punctuation.py`: Detect newly unmatched prose closings without treating technical notation as prose.
- `prose_units.py`: Group a document's rewriteable prose into the logical units verification compares.
- `publication_render.py`: Render the exact publication bytes a candidate must reproduce, marker lines included.
- `semantic_scope.py`: Prove bounded raw-text equivalences without discarding semantic scope.
- `structure_checks.py`: Report structural drift in headings, links, emphasis, fences, breaks, and table pipes.
- `text_signature_spans.py`: Markdown and code spans of verified text: the visible text of a markdown line, inline and multiline code ranges, delimiter matching, and the exact API navigation breadcrumb.
- `text_signatures.py`: Derive visible text, inline-code, delimiter-matching, and multiline-construct signatures.
- `unicode_security.py`: Report unsafe controls, confusable skeletons, normalization traps, and script mixing.
- `unicode_tables.py`: Confusable, bidirectional-control, mojibake, and semantic-risk term tables.
- `verbatim_overlap.py`: Measure verbatim overlap between source and rewrite, ignoring text no patch touched.
- `verdicts.py`: Verdict constants, finding and policy records, and the verification result projection.

## Command areas whose handler reaches this folder

- [`kaizen.py manage engines`](../../../CLI/MANAGE/engines/CLI_MANAGE_engines.md)

## Calls into other folders, as caller and callee pairs

- [`kaizen_components/reprose_engine/classification`](classification.md): 15
- [`kaizen_components`](../../kaizen_components.md): 10
- [`kaizen_components/reprose_engine/markdown`](markdown.md): 9
- [`kaizen_components/reprose_engine`](../reprose_engine.md): 1
- [`kaizen_components/reprose_engine/campaign`](campaign.md): 1

## Calls from other folders, as caller and callee pairs

- [`tests/reprose`](../../tests/reprose.md): 202
- [`kaizen_components/reprose_engine/campaign`](campaign.md): 5
- [`kaizen_components/reprose_engine/analysis`](analysis.md): 4
- [`kaizen_components/reprose_engine/classification`](classification.md): 4
- [`kaizen_components/reprose_engine/runners`](runners.md): 2
- [`kaizen_components/manage`](../manage.md): 1
- [`kaizen_components/reprose_engine/coordination`](coordination.md): 1
