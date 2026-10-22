# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"messages"}
"""English help, denial and recovery sentences for kaizen_components/reprose_engine."""

PACK = {'deny.engine_delete_not_confirmed': 'answer {affirmative} to delete campaign {identifier}; any other '
                                     'answer keeps it',
 'prompt.engine.delete_campaign': 'Delete campaign {identifier} ({name})? This removes {folder} and its '
                                  '{files} file(s). The work folder {work} and the source documents stay. '
                                  '{affirmative} or {negative}',
'campaign.helper.lock.access': 'cannot access lock {path}: {error}',
 'campaign.helper.lock.acquire': 'cannot acquire lock {path}: {error}',
 'campaign.helper.lock.directory': 'cannot prepare lock directory for {path}: {error}',
 'campaign.helper.lock.reentered': 'the same lock instance cannot be entered twice: {path}',
 'campaign.helper.lock.registry': 'thread lock registry drifted for {identity}',
 'campaign.helper.lock.release': 'cannot release lock {path}: {error}',
 'campaign.helper.lock.timeout': 'timed out acquiring lock {path}',
 'campaign.helper.lock.timing': 'timeout must be nonnegative and poll_interval positive',
 'campaign.helper.marker.exclude': 'subject marker manifest_exclude must be strings: {path}',
 'campaign.helper.marker.keys': 'subject marker carries unknown keys {fields}: {path}',
 'campaign.helper.marker.kind': 'subject marker declares kind {actual}, expected {expected}: {path}',
 'campaign.helper.marker.load': 'cannot load subject marker from {path}: {error}',
 'campaign.helper.marker.object': 'subject marker must be a JSON object: {path}',
 'campaign.helper.marker.schema': 'subject marker declares schema_version {actual}, expected {expected}: '
                                  '{path}',
 'campaign.helper.marker.skill': 'subject marker skill must be one path component: {path}',
 'campaign.helper.root.refused': 'campaign root refused: {error}',
 'campaign.helper.root.undeclared': 'no campaign root is declared: call bind(root) or set {variable} to '
                                    'the campaign directory',
'campaign.validation.forward': '{detail}',
 'campaign.validation.init.config_version': 'campaign config schema_version must be 1: {path}',
 'campaign.validation.init.deal_integrity': 'deal lost or duplicated a row',
 'campaign.validation.init.entry_plain': 'source entry must be a plain file: {path}',
 'campaign.validation.init.entry_unavailable': 'source entry escapes or is unavailable: {path}: {reason}',
 'campaign.validation.init.folder_pair': 'campaign-files folder and work folder name different campaigns: '
                                         '{campaign}, {work}',
 'campaign.validation.init.lock': 'cannot lock campaign authority: {error}',
 'campaign.validation.init.markdown_duplicate': 'duplicate or case-colliding Markdown path: {path}',
 'campaign.validation.init.markdown_empty': 'source root contains no Markdown files: {path}',
 'campaign.validation.init.mode': 'authoring mode must be one of {choices}, not {value}',
 'campaign.validation.init.name': 'campaign name refused: {error}',
 'campaign.validation.init.no_clobber': 'refusing to replace existing file: {path}',
 'campaign.validation.init.occupied': 'campaign.json or manifest.json already exists in {folder}; '
                                      'initialize another campaign in an empty campaign-files folder',
 'campaign.validation.init.policy_missing': 'engine default policy is missing: {path}',
 'campaign.validation.init.registry': 'the campaign database refused campaign {campaign}, so its folders '
                                      'were removed: {error}',
 'campaign.validation.init.repin_classification': 'Use kaizen.py {manage} {engines} {reprose} {preview} '
                                                  '"{path}" {output} and its activation command to update '
                                                  'pinned classification.',
 'campaign.validation.init.repin_load': 'repinned campaign does not load: {error}',
 'campaign.validation.init.replace': 'cannot replace {path}: {error}',
 'campaign.validation.init.retained_folders': '{error}; allocated folders kept because they hold files: '
                                              '{folders}',
 'campaign.validation.init.root_refused': 'campaign root refused: {error}',
 'campaign.validation.init.shard_empty': '{files} markdown file(s) cannot fill {shards} shards; every '
                                         'shard must receive at least one file',
 'campaign.validation.init.shard_load': 'written shard does not load: {error}',
 'campaign.validation.init.shard_positive': 'shard count must be a positive integer, not {value}',
 'campaign.validation.init.skill': 'skill must be one nonempty path component',
 'campaign.validation.init.source_declared': 'source root lies outside every declared root: {path}',
 'campaign.validation.init.source_directory': 'source root must be a directory: {path}',
 'campaign.validation.init.source_unavailable': 'source root is unavailable: {path}: {reason}',
 'campaign.validation.init.source_volume': 'source root lies on another volume than the tool root, outside '
                                           'the selected project root: {path}',
 'campaign.validation.label.config': 'campaign config',
 'campaign.validation.layout.exhausted': 'no free campaign ID remained in the bounded minute allocation '
                                         'window',
 'campaign.validation.layout.identifier': 'not a campaign ID: {value}',
 'campaign.validation.layout.outside': 'campaign location is outside every allocated folder of {campaigns} '
                                       'and of {work}: {location}',
 'campaign.validation.layout.timezone': 'allocation time must be timezone-aware'
}
