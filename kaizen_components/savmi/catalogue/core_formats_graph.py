"""Explicit formatted consumers under the graph.* message keys."""

CORE_GRAPH_FORMAT_KEYS = frozenset({
    'graph.invariant.child_order',
    'graph.invariant.dangling_edges',
    'graph.invariant.edge_endpoints',
    'graph.invariant.edge_union',
    'graph.invariant.placement',
    'graph.invariant.symbol_parent',
    'graph.invariant.unknown_reason',
    'graph.invariant.unresolved_owner',
})
