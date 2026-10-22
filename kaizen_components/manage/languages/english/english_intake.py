# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"messages"}
"""English source intake and selection guidance for kaizen_components/manage."""

PACK = {'intake.assessment': 'assess the exact source video URL or transcript path before staging it',
 'intake.busy': 'finish the prepared request for this store before starting another intake operation',
 'intake.field.frame_manifest_path': 'optional frame manifest in the same video folder; assets remain at '
                                     'their original paths',
 'intake.field.request_id': 'stable retry identity; reuse the same complete request after an interruption',
 'intake.request': 'retry the same complete prepared request with unchanged source assets',
 'intake.verify': 'record VERIFIED_ACCEPTABLE source-conformance evidence with no findings for this exact '
                  'candidate hash and destination'}
