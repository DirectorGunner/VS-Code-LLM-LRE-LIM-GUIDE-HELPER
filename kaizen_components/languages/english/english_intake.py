# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"messages"}
"""English source intake and selection guidance for kaizen_components."""

PACK = {'intake.assets': 'restore the pinned source assets or stage a new generation before continuing',
 'intake.identity': 'name the exact registered store, object key, and positive integer generation',
 'intake.lineage': 'supply exact from_store_id, candidate_id, and verification_id for digest admission',
 'intake.ownership': 'select a research revision and tasks or questions belonging to that research record',
 'intake.package_conflict': 'use a new generation; the existing package and lineage are immutable',
 'intake.package_invalid': 'supply an intact youtube-v1 package with exact typed fields and canonical '
                           'unit/package hashes',
 'intake.package_missing': 'name an existing exact object key and positive generation',
 'intake.selection': 'supply an authored statement, support|contradiction|context relation, rationale, and '
                     '1..100 distinct existing unit keys',
 'intake.selector': 'supply offset >= 0, limit 1..500, kind caption|frame, and a finite nonnegative time',
 'intake.source.changed': 'retry after source files stop changing and review the new source hashes',
 'intake.source.invalid': 'resubmit a valid YouTube transcript or frame manifest with the named field '
                          'corrected',
 'intake.source.path': 'select existing source files inside the same generation/transcriptor/YT_transcripts '
                       'channel/video folder without links or parent traversal',
 'intake.source.read': 'restore readable source files at the declared paths and retry',
 'intake.store_io': 'inspect store access and retry the same request after resolving the filesystem or '
                    'SQLite error',
 'intake.store_location': 'register the ingest store at db/ingest.db or the digest store at db/digest.db',
 'intake.store_missing': 'stage or admit a package before reading this store',
 'intake.store_role': 'name an ingest or digest content store',
 'intake.store_schema': 'register a new supported content store; inspect the existing database without '
                        'repurposing it'}
