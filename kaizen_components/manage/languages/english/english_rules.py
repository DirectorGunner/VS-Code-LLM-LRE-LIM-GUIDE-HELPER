# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"messages"}
"""English rule and definition authoring vocabulary for kaizen_components/manage."""

PACK = {'rules.field.application': 'exact items, documents, expected_heads and authorization, with optional deletions; '
                            'each authorization is qa_id plus content_hash, and each deletion is the entity_id and '
                            'expected_revision_id of a published item the documents no longer list',
 'rules.field.assignments': 'complete placement changes: entity_id, expected_revision_id and '
                            'display_id/order/document_id for the target',
 'rules.field.conversion_archive_id': 'verified individual conversion archive linked to retire_archive_id',
 'rules.field.convert_archive_id': 'rules machine sync only: prepare separate unpublished candidates and '
                                   'explicit dispositions from a verified instruction archive',
 'rules.field.dispositions': 'one source_id, action (published or archive for inactive records), and '
                             'revision_ids list per preserved instruction',
 'rules.field.document': (    'complete versioned destination document metadata, including document_id, kind, edit_ownership and '
    'coverage; load_when is optional for a project document, and omission excludes its progressive disclosure '
    'list line'),
 'rules.field.documents': 'layout destinations keyed by document_id, each containing path and metadata',
 'rules.field.first_order': 'first destination item position, default 1',
 'rules.field.item': 'create: exact body, optional term, metadata and placement; edit: entity_id, '
                     'expected_revision_id and changed fields',
 'rules.field.migrate_sources': 'project sync: explicit path, expected_sha256 and versioned metadata '
                                'declarations; preserve raw originals and prepare individual drafts '
                                'without publication',
 'rules.field.migration': (    'rules project edit --apply: exact mixed application with a template transition; the '
    'template selects docs/BOOTSTRAP.md, content, expected_sha256 and its own Scope authorization; all '
    'selections require existing Scope authority'),
 'rules.field.path': 'destination path relative to the selected repository; on rules sync with request_id '
                     'alone, a configured source path whose current exact spans are recorded as drafts '
                     "chained to each item's head without modifying the file",
 'rules.field.preserve_stored_instructions': 'rules machine sync only: preserve stored operating '
                                             'instructions, histories, mirrors and effective protected '
                                             'paths without conversion or retirement',
 'rules.field.published_snapshot': "true for explicit first-install import of this noun's published source "
                                   'files; verifies hashes and records unknown ancestry/review truthfully',
 'rules.field.recovery': 'hash --apply only: resume or restore the publication named by request_id',
 'rules.field.repair': 'hash --apply: list of document_id, exact published revision_id and '
                       'observed_sha256; restores published bytes and archives observed edits',
 'rules.field.request_id': 'stable nonblank request ID; changed inputs require a new ID',
 'rules.field.retire_archive_id': 'rules machine edit --apply: exact preserved instruction archive to '
                                  'retire after published replacement verification',
 'rules.field.source_path': 'supplied file path; original bytes and individual item locations are '
                            'preserved before drafting',
 'rules.field.target': 'draft target: item; edit also accepts number, order or move'}
