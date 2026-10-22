# kaizen-language-pack {"kind":"language_pack","language":"english","schema_version":1,"role":"messages"}
"""English help, diagnostic and recovery sentences for kaizen_components/graph/knowledge."""

PACK = {
'runtime.manage.adapters.graph.chooser_failed': 'the chooser was not rewritten after publication: {value}',
 'runtime.manage.adapters.graph.id_required': 'resubmit with {flag_id} <node id>',
 'runtime.manage.adapters.graph.mode': 'resubmit with {flag_mode} {mode_neighbourhood} or {flag_mode} '
                                       '{mode_impact}',
 'runtime.manage.adapters.graph.node_missing': 'name a node id the store holds; '
                                               '`{command_manage_graph_search}{value} {flag_query} <text>` '
                                               'lists candidates',
 'runtime.manage.adapters.graph.positive_integer': 'resubmit with a positive integer {flag}{bound}',
 'runtime.manage.adapters.graph.publication_retry': 'resolve the named failure and run '
                                                    '`{command_manage_graph_rebuild}{value}` again',
 'runtime.manage.adapters.graph.rebuild': 'run `{command_manage_graph_rebuild}{value}` to rebuild this '
                                          "checkout's graph",
 'runtime.manage.adapters.graph.reconcile': 'run `{command_manage_graph_reconcile}{value}` to derive this '
                                            "checkout's source graph",
 'runtime.manage.adapters.graph.recovery_copies': 'keep the named recovery copies for inspection, since '
                                                  'the store, page and registration may describe different '
                                                  'builds; {action}',
 'runtime.manage.adapters.graph.refresh': 'kaizen.py {command_manage_graph_reconcile}{value}',
 'runtime.manage.adapters.graph.registration_missing': 'no registration for this checkout',
 'runtime.manage.adapters.graph.revision_missing': 'resubmit with a revision number the store holds, or '
                                                   'omit {flag_revision} for the newest',
 'runtime.manage.adapters.graph.seed_conflict': 'name the seed once: {flag_query} <text> or {flag_id} '
                                                '<node id>, never both',
 'runtime.manage.adapters.graph.seed_missing': 'search walks from a seed and none was named',
 'runtime.manage.adapters.graph.seed_required': 'resubmit with {flag_query} <text> or {flag_id} <node id>',
 'runtime.manage.adapters.graph.select': 'run `{command_manage_graph_select}{value}` to build this '
                                         "checkout's graph",
 'runtime.manage.adapters.graph.store_missing': 'the registered store file {store_path} is missing',
 'runtime.manage.adapters.graph.upper_bound': ' at most {upper} ({upper_name})',
 'runtime.manage.adapters.graph.verbs': 'use {verb_select}, {verb_rebuild}, {verb_reconcile}, '
                                        '{verb_search}, {verb_return} or {verb_wiki}',
'graph.invariant.child_order': 'every child ordered once',
 'graph.invariant.dangling_edges': 'dangling edges {edges}',
 'graph.invariant.edge_endpoints': 'edge endpoints alive',
 'graph.invariant.edge_union': 'edge end outside the union {source} {target}',
 'graph.invariant.placement': 'every node placed',
 'graph.invariant.symbol_parent': 'symbol parent missing {parent}',
 'graph.invariant.unknown_reason': 'unknown reason {reason}',
 'graph.invariant.unresolved_owner': 'unresolved site on an unknown node {owner}',
'runtime.manage.graph.build.busy': 'close every process reading the store and retry; the earlier store is '
                                    'still in place',
 'runtime.manage.graph.build.checkout': 'the retained store belongs to a different checkout',
 'runtime.manage.graph.build.lock': 'wait for the running build to finish and retry',
 'runtime.manage.graph.build.reload': 'the candidate store did not reload to the payload it was written '
                                      'from',
 'runtime.manage.graph.build.restore': "restore the selected folder's own graph store before rebuilding",
 'runtime.manage.graph.build.source': 'restore access to the named source or wait for filesystem changes '
                                      'to finish, then retry; the previous graph remains in place',
 'runtime.manage.graph.build.unstable': 'restore access to the named source files and wait for writes to '
                                        'finish, then retry; the previous graph remains in place',
 'runtime.manage.graph.configuration.bound': 'declare `{target}` at or below `{limit}` in {filename}',
 'runtime.manage.graph.configuration.names': 'literal component names',
 'runtime.manage.graph.configuration.paths': 'canonical root-relative paths using / separators',
 'runtime.manage.graph.configuration.policy': 'declare `{setting}` as a string with one of {expected} per '
                                              'nonblank line, without surrounding whitespace',
 'runtime.manage.graph.contract.accounting': 'relationship accounting must describe calls',
 'runtime.manage.graph.contract.kinds': 'node accounting must describe source kinds',
 'runtime.manage.graph.contract.node': 'source node kind or containment does not match',
 'runtime.manage.graph.contract.relationships': 'relationships must be static calls between source nodes',
 'runtime.manage.graph.contract.sites': 'call evidence sites must be resolved or candidate',
 'runtime.manage.graph.contract.unresolved': 'unresolved sites must describe calls',
 'runtime.manage.graph.contract.variants': 'historical node variants must describe source kinds',
 'runtime.manage.graph.contract.version': 'relationship version does not match',
 'runtime.manage.graph.error.prefix': '{kind}: {reason}',
 'runtime.manage.graph.page.element': 'the rendered page lacks its data element or its closing tag',
 'runtime.manage.graph.page.markers': 'the template must carry each marker exactly once, in order',
 'runtime.manage.graph.page.payload': 'the rendered page does not embed the payload it was rendered from',
 'runtime.manage.graph.page.views': 'view files {present} differ from the declared {declared}',
 'runtime.manage.graph.project.directory': 'name an existing project directory',
 'runtime.manage.graph.project.empty': 'an empty repository path',
 'runtime.manage.graph.project.missing': 'no directory at the path',
 'runtime.manage.graph.project.outside': 'the repository lies under no declared root',
 'runtime.manage.graph.project.repository': 'name an existing project directory after {flag}',
 'runtime.manage.graph.project.roots': 'move the repository under one of the roots named, or declare a '
                                       'root that holds it',
 'runtime.manage.graph.publish.copy_cleanup': 'recovery copy {path} was not removed: {reason}',
 'runtime.manage.graph.publish.digest': "the live {label}'s digest differs from the one it was published "
                                        'with',
 'runtime.manage.graph.publish.directory_cleanup': 'recovery directory {path} was not removed: {reason}',
 'runtime.manage.graph.publish.join': '{left}; {right}',
 'runtime.manage.graph.publish.label_page': 'page',
 'runtime.manage.graph.publish.label_store': 'store',
 'runtime.manage.graph.publish.recovery': 'no free recovery directory under {root}',
 'runtime.manage.graph.reads.revision': 'revision {revision} is not held; the store holds revisions 1 to '
                                        '{count}',
 'runtime.manage.graph.store.integrity': 'candidate store failed its integrity check: {verdict}',
 'runtime.manage.graph.store.sidecar': 'sidecar {name} present',
 'runtime.manage.graph.typescript.exchange': 'exchange file survived {path}'
}
