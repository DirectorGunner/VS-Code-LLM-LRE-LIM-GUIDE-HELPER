# `kaizen_components/reprose_engine/conformance`

[Up: `kaizen_components/reprose_engine`](../reprose_engine.md) · [Codebase wiki](../../CODEBASE_WIKI.md)

Conformance process of reprose campaigns: organize documentation into a skill whose folder and file names say what each file holds, one complete subject per file within the line limit, with nothing added inside a file.

## Files

- `__init__.py`: Conformance process of reprose campaigns: organize documentation into a skill whose folder and file names say what each file holds, one complete subject per file within the line limit, with nothing added inside a file.
- `apply.py`: Apply: one deploy task's file outcome in a target root, checked before and after.
- `assembly.py`: Assembly: one round's operations put together from the engine's own, the repairs and the decompose answers, and each unit's text as the decompose step reads it.
- `catalog.py`: Topic catalogs: the JSON lists of reference files and their "Open when" summaries a skill root's reference tree carries.
- `clutter.py`: Clutter: the residue a documentation export leaves, which the engine removes itself with no model call.
- `code_language.py`: Code language: the language a reader takes a fence that names none to be in.
- `code_shape.py`: Code shape: whether a fence's code reads as code of the language a reader would take by default.
- `code_syntax.py`: Code syntax: each code block's normalized language and the class of code it holds.
- `contracts.py`: Strict contracts the conformance steps share: sealed artifacts, refusals, JSON, bytes and physical lines.
- `defects.py`: Source defects: damage a source already holds, reported so that a declared repair can fix it.
- `deployment.py`: Deployment: the owner's approval of one reviewed candidate for one target root, and the deploy tasks it creates.
- `fixes.py`: Fixes: what a reviewer gives with a rejection, checked against the candidate it reviewed and applied to the proposal.
- `identity.py`: Identity: the digest of the running conformance implementation, which every artifact carries.
- `inventory.py`: Inventory: the conformance snapshot of a campaign's whole source root.
- `markdown.py`: Markdown blocks: the byte-exact structure conformance cuts, moves and checks.
- `model_contract.py`: Model contract: the three conformance roles, their instructions, their response schemas and the request bounds.
- `model_requests.py`: Model requests: what the repair, decompose and review steps of conformance send the model.
- `naming.py`: Naming rules for conformance outputs.
- `navigation.py`: Navigation: the anchors and links of Markdown files, where links point after their files move, and whether every reference is reachable.
- `panel.py`: The conformance page of the Reprose monitor window, acting on the campaign the window shows.
- `panel_actions.py`: Bounded Qt actions of the conformance page: each operation on the shown campaign runs on one worker thread.
- `panel_forms.py`: Accessible inputs, operation buttons and candidate inspection for the conformance page of the shown campaign.
- `panel_shared.py`: The members the ConformancePanel parts share, declared once so a type checker can follow them from part to part.
- `paths.py`: Paths conformance reads, writes and stores.
- `pipeline.py`: Pipeline: a campaign's conformance steps as tasks in the campaign database.
- `proposal.py`: Proposal: the operations of one conformance round, checked against the inventory before anything renders.
- `provider.py`: Provider: the conformance roles' model calls through the contained provider transports.
- `render.py`: Render: the candidate a proposal makes, built only from source bytes and declared operations.
- `reprose.py`: Code the Reprose parser finds inside prose, for code-in-prose findings.
- `review.py`: Review: the decisions a reviewer makes on what verification cannot prove, bound to one verified candidate.
- `review_rounds.py`: Review rounds: the parts of a review round that need no step of their own, which ``pipeline``'s steps call.
- `service.py`: Service: the conformance operations of one campaign, over the campaign database and its conformance artifacts.
- `session.py`: Session: the monitor's runner of one campaign's conformance operations.
- `skill_profile.py`: Skill profile: the owner's skill conventions, rendered into a candidate's generated files and checked on it.
- `skill_profile.toml`
- `source_guard.py`: Deploy targets cannot touch a campaign's files.
- `splitting.py`: Splitting: the engine's cut of a unit over the line limit that holds code, into parts that each fit the limit.
- `tasks.py`: Deploy tasks: the file outcomes that make one target root hold an accepted candidate exactly.
- `templates.py`: Templates: the rules of conformance that hold for some languages, documents or profiles only, read from the engine's content templates.
- `texts.py`: Resolve operation presentation from replaceable language packs.
- `units.py`: Units: Markdown blocks closed by their dependencies, the smallest pieces conformance places.
- `verify.py`: Verify: the structural evidence that a staged candidate is exactly what its proposal declares, and conforms.

## Calls into other folders, as caller and callee pairs

- [`kaizen_components/reprose_engine/database`](database.md): 28
- [`kaizen_components`](../../kaizen_components.md): 24
- [`kaizen_components/reprose_engine`](../reprose_engine.md): 9
- [`kaizen_components/reprose_engine/classification`](classification.md): 4
- [`kaizen_components/reprose_engine/campaign`](campaign.md): 2
- [`kaizen_components/reprose_engine/monitor`](monitor.md): 2
- [`kaizen_components/reprose_engine/controllers`](controllers.md): 1
- [`kaizen_components/reprose_engine/markdown`](markdown.md): 1
- [`kaizen_components/reprose_engine/runners`](runners.md): 1
- [`kaizen_components/savmi/catalogue`](../savmi/catalogue.md): 1

## Calls from other folders, as caller and callee pairs

- [`tests/reprose`](../../tests/reprose.md): 157
- [`kaizen_components/reprose_engine/campaign`](campaign.md): 2
- [`kaizen_components/reprose_engine/monitor`](monitor.md): 2
- [`tests/records`](../../tests/records.md): 2
- [`kaizen_components/reprose_engine/coordination`](coordination.md): 1
