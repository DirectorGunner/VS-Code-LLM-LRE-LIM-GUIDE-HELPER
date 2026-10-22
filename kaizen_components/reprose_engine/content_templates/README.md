# Content templates

The Reprose engine reproses and conforms documentation for use by inference models: technical manuals become skill reference material, and documentation becomes more appropriate for model consumption once retrieval and graph relationships choose which file a model loads into context. These templates serve its authoring, which rewrites the prose of each source file while every protected byte stays exact; conformance then organizes the result.

Templates decide which source ranges remain exact and how eligible prose is grouped and presented to runners. The engine discovers TOML files recursively; adding a rule or authoring policy in an enabled pack requires no Python registration. Python owns Markdown structure, balanced scanning, offset mapping, bounded execution, and verification. Templates cannot invoke commands, release protected source bytes, alter model settings, or disable verification.

## Operator workflow

```powershell
$env:PYTHONIOENCODING = "utf-8"
$reprosePython = "$env:DEVROOT/Python/venvs/kaizen/Scripts/python.exe"
$reproseCampaign = "work/<campaign>"
& $reprosePython kaizen.py manage engines reprose --list_templates --output_json
& $reprosePython kaizen.py manage engines reprose --validate_templates --output_json
& $reprosePython kaizen.py manage engines reprose --explain_content $reproseCampaign --rel "library-api/references/encoding.md" --output_json
& $reprosePython kaizen.py manage engines reprose --preview_templates $reproseCampaign --output_json
```

Inspect newly protected ranges, `assignment_changes`, errors, and `complete`. Assignment changes distinguish added/removed editable ranges from changes to their grouping. Run the preview's `next_command` to activate its exact digest after controllers settle. Activation retains catalog bytes and an ownership/assignment baseline, preserves historical completion identities, and starts no model. A changed configuration, source, engine, baseline, or catalog requires another preview. Ordinary launches need no template flags or manual cache deletion.

For the initial migration of an existing campaign, both preview and activation accept `--baseline_report <ownership.jsonl.gz>` captured using that campaign's pre-migration parser. The report must cover the exact manifest and match every source digest. Treat this operator-supplied report as reviewed migration evidence. Later activations use the retained, hash-validated baseline automatically. `--catalog_sha256 <retained-digest>` on preview selects historical definitions for rollback; the returned activation command preserves that choice. Rollback changes definitions, while using the installed matching algorithms.

Diagnostics use no providers, credentials, claims, or leases. Explain uses repository definitions; normal execution uses the campaign's immutable snapshot. Large previews use bounded local parser processes and join them before returning. Check `$LASTEXITCODE`; JSON output is one document. `complete=false` cannot authorize activation.

## Add a rule

Place the following in `common/document_markers.toml`, then run the workflow above:

```toml
schema_version = 1

[[rules]]
id = "common.document.toc_placeholder"
revision = 1
description = "Preserve a table-of-contents placeholder inside prose."
rationale = "A document-generation placeholder is literal source data."

[rules.scope]
containers = ["inline", "table_cell"]

[rules.match]
kind = "literal"
values = ["{{TOC}}"]

[rules.effect]
action = "preserve"
content_kind = "document.placeholder"
reason = "The placeholder must remain byte-identical."

[[rules.fixtures]]
name = "mixed"
input = "Expand {{TOC}} before continuing."
protected = ["{{TOC}}"]
rewrite = ["before continuing."]

[[rules.fixtures]]
name = "narrative"
input = "Read the table of contents before continuing."
protected = []
rewrite = ["Read the table of contents before continuing."]
```

Use a descriptive, globally unique ID and positive integer revision. Exact definition bytes determine identity; changing whitespace changes the catalog digest too. Every rule requires positive and negative fixtures; include mixed prose for substring rules. `protected` lists exact matched substrings in source order, including whitespace. `rewrite` lists substrings that this rule must leave untouched. Fixtures test that rule's contribution, while parser tests verify its interaction with Markdown and other rules. Larger fixtures may use `input_file = "fixtures/cpp/example.txt"` instead of `input`. File paths must remain inside the catalog; links and junctions are refused.

## Scope and matching

`profiles.toml` chooses the default profile and enabled ownership packs. Organize packs by document syntax or programming language: `common` holds shared document conventions and `cpp` holds C++ reference syntax. Rules must identify syntax, data shapes, or document conventions independently of publisher, product, hostname, library identifiers, or a particular source filename. Use neutral positive and negative fixtures from more than one naming convention. Structural grammar definitions remain shared parser/verifier inputs. Every profile includes `common`. New TOML files in enabled packs are automatically selected. A new pack requires inclusion in a profile.

Scope supports `containers`, optional `paths` globs, and regex context fields `heading`, `previous_line`, and `next_line`. Paths use slash-separated manifest relations and case-insensitive glob matching consistently across hosts; `*` may cross a slash. Other matches are case-sensitive unless their flags say otherwise. Line and inline views remove immutable list/quote prefixes; paragraph views retain exact line endings and map wrapped container text back to original positions. A table cell is a separate view. Block rules scan the original document within their bound. File rules match the manifest relation, then preserve the complete file. Structural protection always wins over rewriting.

| Primitive | Fields and behavior |
| --- | --- |
| `literal` | `values`: exact alternatives, longest first; optional `mode` (`find`, `match`, `fullmatch`). |
| `sequence` | `values`: exact tokens separated by one or more spaces/tabs. |
| `regex` | Exactly one of `pattern` or `pattern_ref`; optional numeric Python `re` flags, named `capture`, and `mode`. |
| `repeated_regex` | Regex fields plus `minimum_matches` (default 2) and `separator` (default spaces/tabs). Returns each selected record in a contiguous qualifying group. |
| `balanced` | Distinct literal `open` and `close`; handles nested delimiters, quotes, and escapes. |
| `block` | Literal `open` and `close`; returns through the first close. |
| `fence_copy` | No field of its own; for a rule in a `block` container. The first line that is not blank after a fenced code block, opening no fence, whose text with every run of whitespace collapsed is the block's: the copy an export writes after a block. A linear scan of lines, so it reads a document of any size. |
| `any` | `children`: union of child ranges. |
| `all` | `children`: requires every child to match; returns the first child's ranges. |
| `not` | One child; returns the whole unit only if the child does not match. Use as a condition inside `all`. |

Every matcher supports `max_chars` and `whole_unit`. Default input bound is 262,144 characters; delimited scans additionally default to 65,536 characters from their opener. Regex calls get a 0.1-second budget, one 2-second retry, and a 2,000,000-character ceiling. An exhausted bound, missing capture, empty ownership match, or unmatched delimiter is an error naming the rule. Unknown fields or fields inapplicable to a primitive are refused. Schema nesting is bounded; executable expressions and recursive rule references are unsupported.

Effects are `preserve` or `review`. Preserve matches combine without releasing protected bytes. Inline ownership applies after structural parsing: inserting a preservation rule cannot split a recognized code fragment into newly editable pieces. Whitespace around the resulting editable fragments stays source-owned. A review overlapping eligible source blocks authoring with its source line and rule ID; explain shows the review range. Already immutable code does not become reviewable prose. Use `prose_boundary = true` for complete data records that separate narrative units, so repetition checks do not concatenate unrelated prose across data. Do not set it on ordinary identifiers or punctuation within a sentence.

`patterns` tables hold shared structural recognizer definitions (`expression`, numeric `flags`, `rationale`). Their stable references are consumed by parser and verifier algorithms. Extend their lexical alternatives for an existing structural family, or add an ownership rule for a new range shape. Balanced grammar changes require Python and focused tests. Keep semantic acceptance rules, negation checks, and protected-token thresholds outside this catalog.

## Language shapes in the common pack

Documentation written for models mixes narrative with code, commands and data that sit outside fences, so the `common` pack keeps those shapes exact whatever the corpus. Each file is named for the syntax it recognizes:

| File | Shapes kept exact |
| --- | --- |
| `python_statements.toml` | Whole-line imports, function and class headers, decorators, `with`, `for`, `try`, `else` and `finally` headers, returns and assignments, and calls with a keyword argument inside prose. |
| `shell_command_lines.toml` | Command lines after a `$`, `PS` or drive prompt, commands joined by a pipe, `&&` or `\|\|`, environment assignments, and verb-noun commands with dash parameters, alone or inside prose. |
| `javascript_statements.toml` | Whole-line imports, re-exports and requires, variable declarations with a value, function, class, interface, enum, type and namespace headers, call statements ending in a semicolon, block openers and closing braces, and calls holding an arrow function inside prose. |
| `rust_statements.toml` | Whole-line use, extern crate and module declarations, signatures, item headers, let statements, block openers and attributes, and macro invocations and double colon path calls inside prose. |
| `lua_statements.toml` | Whole-line local declarations, function headers, `then`, `do` and `repeat` block lines, calls and table fields. |
| `markup_elements.toml` | XML declarations, processing instructions, doctypes and character data, and elements holding data on their own line or as one token inside prose, except HTML text tags such as `p`, `li` or `td`, whose content is prose. The parser already keeps every tag exact. |
| `structured_values.toml` | JSON members and bracket lines, YAML keys with a typed value or a block indicator and compound keys with no value, and TOML table headers and typed keys, a shape that option assignments such as `--level=2` share. |
| `math_equations.toml` | Primed equations, signed decimal and exponent numbers including ones written without a leading zero, expressions without spaces that join a number to a single letter or a call or that hold a product or power, which also keeps codes such as `U+0041` exact, and equations or inequalities between single letter, numeric or function terms. |
| `comment_tails.toml` | Lines where a `//` comment is followed by code ending in a semicolon or brace: flattened code, kept exact until conformance repairs it. |

A whole-line rule matches only a line that holds nothing but the statement, so a sentence that begins like code stays prose. An inline rule needs syntax that narrative does not produce: a keyword argument, an arrow, a macro's exclamation mark, a double colon, or an operator between a number and a single letter. A number joined to a word by a hyphen, such as `32-bit`, and a range, such as `1-100`, stay prose. A single letter joined to a number, as in `n-1`, stays exact even when it is a label such as `3-D`, because the shape cannot tell the two apart. The verifier already reports a rewrite that changes a number or its sign.

These rules change no profile. Both profiles, `common` and `cpp-api`, include the `common` pack, so every campaign gains them and the default stays `cpp-api`. A pack is added only for syntax that one family of corpora needs, as `cpp` is for C++ reference pages.

A pattern must run in time proportional to the line, because a match over the regex budget refuses the whole file. A greedy class before a closing delimiter, such as `\([^\r\n]*\)`, backtracks over every later delimiter when the rest of the line fails, and a lazy part nested in another repeats that work for every candidate. Prefer brackets balanced to a fixed depth with possessive repeats, as in `\((?:[^()\r\n]|\([^()\r\n]*+\))*+\)`, classes that exclude the delimiter after them, a possessive scan to the line end checked by a lookbehind for its last character, bounded repeats for chains that could restart at every term, and a lookbehind that refuses to start inside such a chain. Time each new rule on lines of 20,000 and 80,000 characters built from its fixtures: a linear pattern takes about four times as long on the longer line.

## Names and export residue

A span of two or more words must change, so a name left to authoring is renamed, such as an article put before a bold button. `common/inline_names.toml` keeps names exact: bold text of up to eight words with no sentence break inside, such as a button, a menu path or a field; link text in title case, which names the page or section it links to; and a whole paragraph, list item or table cell that is a title-case name, such as an entry in a list of fields. The last is a paragraph rule, since code detection also judges pieces of a line by the line rules. `common/document_conventions.toml` keeps two kinds of export residue exact: a documentation macro the export did not expand, a page path and a field name between percent signs, and the copy of a code block an export wrote right after it, flattened onto one line, which the `fence_copy` kind finds and conformance removes.

## Conformance rules

`words`, `maps` and `numbers` tables hold named definitions beside the patterns: a list of strings (`values`), a table of strings (`values`) or a whole number (`value`), each with a `description`. Like patterns, they are read from every pack whatever the profile, a name repeated in any file is refused, and a name the code asks for that the catalog lacks is refused by that name. Conformance reads every rule of its own that holds for some languages, documents or profiles only from these tables and from patterns, through `conformance/templates.py`, always from this repository catalog rather than a campaign's retained one, and its identity records the catalog digest. The files are `common/code_evidence.toml` (the evidence for a fence's language), `common/code_shapes.toml` (whether code reads as a language's code), `common/code_labels.toml` (fence label aliases and label kinds), `common/code_defects.toml` (the source defect checks), `common/document_clutter.toml` (navigation clutter), `common/file_names.toml` (file name parts and license names), `common/prose_code.toml` (code inside prose) and `common/staging_lines.toml` (the publication marker and split part lines an earlier staging step wrote). Authoring verification reads `common/staging_lines.toml` too, from a campaign's retained catalog, or from this repository catalog when that retained catalog lacks any of its definitions, and the preserve rules keep those lines out of the author's spans. The skill conventions, such as the path limits, live in the skill profile, `conformance/skill_profile.toml`. Change a value in either place to change what conformance does; the Python keeps only the mechanism that reads it.

## Evidence and verification

Explain returns a complete source partition with character offsets, UTF-8 byte offsets including BOM, line/column positions, actions, rule IDs, and reasons. Offsets are half-open. Normalization is not a classification operation. Existing source-repair provenance remains separate.

Catalog definitions and classification code participate in parser/verifier identity. Campaign snapshots bind packets, span banks, replay, and new completion records. Changed source, assignments, or identities invalidate bank reuse and retain displaced bank bytes under `spans/history/`. A historical completion record's validity is distinct from current acceptance: replay never drops protected historical patches to make an old candidate pass. The verifier independently authenticates source ownership and exact protected bytes, including when a caller supplies a forged map.

## Authoring policies and presentation

`common/authoring.toml` defines the default authoring policy and presentation. A paragraph, list item, or table cell is one source-bound unit. Headings, code, metadata, and preservation rules retain their structural protection. Units contain any number of ordered `editable` and `immutable` parts; offsets and protected whitespace come from the source. A runner receives the complete unit and returns patches only for its editable span IDs. Both providers use this contract. File mode requests every unit together; span mode requests and banks one complete unit per call.

For `Passing INVALID_INDEX as index will make this handle Invalid`, both `Passing` and the suffix are editable parts. The intervening ` INVALID_INDEX ` stays immutable. `Use INVALID_INDEX here.` qualifies through its two narrative words even though each individual fragment has one word. The default still excludes an isolated one-word label. This behavior is policy data, with positive and negative fixtures.

| Authoring field | Meaning |
| --- | --- |
| `id`, `revision`, `description` | Unique policy identity, positive revision, and purpose. |
| `priority` | Highest matching priority wins; a tie fails with the conflicting IDs. |
| `scope` | `containers` selects `paragraph` and/or `table_cell`; optional `paths` and `heading` narrow it. |
| `match` | Optional existing bounded matcher applied as a condition on pristine complete-unit text. It does not select replacement offsets. |
| `word_pattern` | Catalog pattern used to count words in parser-owned prose. |
| `minimum_fragment_words` | Minimum words in each editable part. |
| `short_fragment` | Optional `maximum_words` and bounded `match` over the pristine complete unit. Parts at or below this count must fit entirely inside a match. The default excludes incomplete words and short syntax fragments without excluding their surrounding prose. |
| `minimum_unit_words` | Minimum total words across selected editable parts. |
| `unchanged_fragment_max_words` | A part at or below this count may remain exact only within a multi-part unit that changes substantively. Zero requires every part to change. |
| `max_unit_chars` | Fail if a selected source unit exceeds this bounded size; never truncate it. |
| `presentation` | ID of a catalog presentation defining instruction, request, and repair Markdown files. |
| `fixtures` | Exact expected `units` (editable strings per unit) and concatenation-order `immutable` strings. At least one positive and one negative case. Optional `rel` tests path scope. |

To add a variant, copy the policy and fixtures into another TOML file in an enabled pack, assign a unique ID, scope it narrowly, and give it a higher priority. For example, a policy for `project/tutorials/*` can use a different minimum unit word count and presentation while the shared policy continues to handle other paths. Validate and preview before activation. Fixture failures include the policy ID, fixture name, and actual parts. Explain returns `authoring_units` and `authoring_decisions`, including thresholds and reasons for excluding prose.

Presentation files use literal `${document_json}`, `${author_contract_json}`, `${units_json}`, and `${response_contract_json}` substitutions. Repair files additionally require `${defects_json}`. All four/five fields must appear; unknown placeholders, attributes, expressions, external files, and executable templates are rejected. Instructions are literal Markdown. Inserted source and evidence are JSON encoded and never evaluated as template syntax. Template bytes are retained with the catalog, so editing a request also changes its pinned identity.

The generic engine authenticates units before either provider is called. It rejects missing, extra, duplicate, or reordered response parts and independently verifies assembled bytes, token counts/order, numbers, negation, structure, and originality. Repairs include all editable parts of an affected unit. An unchanged short fragment does not exempt the unit from originality checks. A retained catalog without authoring definitions keeps its fragment-selection behavior until a reviewed activation; historical completion records remain unchanged.

Authoring contracts: `tests/reprose/test_template_authoring.py` and `test_unit_runners.py`. Deterministic adapter tests establish transport and verification behavior; they do not measure live model reliability. Content templates do not settle campaign claim ownership.

Focused contracts: `tests/reprose/test_content_templates.py`, `test_content_catalog.py`, `test_content_ranges.py`, `test_template_generality.py`, and `test_content_activation.py`.
