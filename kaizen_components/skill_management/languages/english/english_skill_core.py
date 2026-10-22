# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"messages"}
"""English skill core for kaizen_components/skill_management."""

PACK = {'core.manage.skills.core.confirm_required': 'apply requires {field} {hash} from the current plan in the '
                                             '{flag} payload',
 'core.manage.skills.core.confirmation': 'plan confirmation mismatch: current plan is {expected}; inspect '
                                         'it and confirm again',
 'core.manage.skills.core.escape': 'path escapes managed root {root}: {path}',
 'core.manage.skills.core.no_hosts': 'at least one skill host is required',
 'core.manage.skills.core.plan_errors': 'plan is not applicable: {errors}',
 'core.manage.skills.core.unknown_hosts': 'unknown skill host(s): {hosts}',
 'core.manage.skills.index.apply': 'authoring-index apply failed: {error}{suffix}',
 'core.manage.skills.index.escape': 'planned store index path escapes the store root: {path}',
 'core.manage.skills.index.input': 'authoring-index input changed after planning: {path}',
 'core.manage.skills.index.package': 'authoring-index package target changed after planning: {path}',
 'core.manage.skills.index.parent': 'managed INDEX.md parent changed after planning: {path}',
 'core.manage.skills.index.rollback': '{path}: {error}',
 'core.manage.skills.index.root': 'planned INDEX.md has an unknown managed root: {root}',
 'core.manage.skills.index.target': 'planned INDEX.md is not the managed root target: {path}',
 'core.manage.skills.index.target_file': 'generated INDEX.md must be a regular file: {path}',
 'core.manage.skills.index.target_link': 'generated INDEX.md must not be a link: {path}',
 'core.manage.skills.index.verification': 'authoring-index verification failed: {path}',
 'core.manage.skills.links.appeared': 'link destination appeared after planning: {path}',
 'core.manage.skills.links.apply': 'link apply failed: {error}{suffix}',
 'core.manage.skills.links.create': 'could not create junction {path}: {detail}',
 'core.manage.skills.links.metacharacters': 'Windows junction paths contain cmd.exe metacharacters',
 'core.manage.skills.links.remove': 'refusing to remove changed or non-link path: {path}',
 'core.manage.skills.links.rollback_remove': 'remove {path}: {error}',
 'core.manage.skills.links.rollback_restore': 'restore {path}: {error}',
 'core.manage.skills.links.target': 'link target is not a directory: {target}',
 'core.manage.skills.links.verify': 'created link did not resolve to expected target: {path}',
 'core.manage.skills.rollback.join': '{left}; {right}',
 'core.manage.skills.rollback.suffix': '; rollback failures: {errors}'}
