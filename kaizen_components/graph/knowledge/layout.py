"""Node placement: a three-dimensional position for every node, top-level folders on
a sphere and every child on a sphere around its parent in a direction fixed by a hash of its id, so that proximity
in space means containment and placement, never dependency strength; and a flat plane position with a box, every
leaf one cell and every container packing its children's boxes into snake rows in link order."""
from kaizen_components.message_display import capture as owned_capture, exception as display_exception

import hashlib
import math

import numpy as np

TOP_RADIUS = 220.0
EXTENT_BASE = 4.0
EXTENT_PER_SQRT_DESCENDANT = 2.2
CHILD_ORBIT = 0.75
PLANE_CELL = 14.0
PLANE_GAP = 4.0
PLANE_PAD = 10.0
PLANE_HEADER = 12.0
PLANE_ASPECT = 1.25
SPECTRAL_EPSILON = 1e-6
POLISH_CHILDREN = 64
POLISH_PASSES = 6


def direction(identity):
    digest = hashlib.sha1(identity.encode("utf-8")).hexdigest()
    u = int(digest[:8], 16) / 2 ** 32
    v = int(digest[8:16], 16) / 2 ** 32
    z = 2.0 * u - 1.0
    theta = 2.0 * math.pi * v
    radius = math.sqrt(max(0.0, 1.0 - z * z))
    return radius * math.cos(theta), radius * math.sin(theta), z


def fibonacci_sphere(index, total):
    if total == 1:
        return 0.0, 0.0, 1.0
    z = 1.0 - 2.0 * index / (total - 1)
    radius = math.sqrt(max(0.0, 1.0 - z * z))
    theta = index * math.pi * (3.0 - math.sqrt(5.0))
    return radius * math.cos(theta), radius * math.sin(theta), z


def place(union, edges):
    """Every node's three-dimensional position and flat box; edges are the (source, target) pairs whose counts, rolled
    up to the siblings they part at, order each container's children in the flat plane."""
    children = {}
    for identity, node in union.items():
        children.setdefault(node["parent"], []).append(identity)
    descendants = {}

    def count(identity):
        if identity not in descendants:
            descendants[identity] = sum(1 + count(child) for child in children.get(identity, []))
        return descendants[identity]

    for identity in union:
        count(identity)
    extent = {identity: EXTENT_BASE + EXTENT_PER_SQRT_DESCENDANT * math.sqrt(descendants[identity]) for identity in union}
    positions, radial = {}, {}
    top = sorted(children.get(None, []))
    for index, identity in enumerate(top):
        x, y, z = fibonacci_sphere(index, len(top))
        positions[identity] = (TOP_RADIUS * x, TOP_RADIUS * y, TOP_RADIUS * z)
    queue = list(top)
    while queue:
        parent = queue.pop()
        px, py, pz = positions[parent]
        orbit = CHILD_ORBIT * extent[parent]
        for child in sorted(children.get(parent, [])):
            dx, dy, dz = direction(child)
            positions[child] = (px + orbit * dx, py + orbit * dy, pz + orbit * dz)
            queue.append(child)
    radial = plane(children, sibling_links(union, edges))
    if __debug__ and not (len(positions) == len(union) and len(radial) == len(union)):
        raise display_exception(AssertionError, 'graph.invariant.placement')
    return positions, radial, descendants


def sibling_links(union, edges):
    """Per container, the link counts between its children: every edge counts once, at the container where the chains
    of its two ends part, between the two children that hold them; an edge whose one end holds the other counts
    nowhere. Keys are container ids, None for the top level; values map a child to its linked siblings and counts."""
    parent = {identity: node["parent"] for identity, node in union.items()}
    chains = {}

    def chain(identity):
        if identity not in chains:
            out, current = [], identity
            while current is not None:
                out.append(current)
                current = parent[current]
            out.reverse()
            chains[identity] = out
        return chains[identity]

    links = {}
    for source, target in edges:
        if __debug__ and not (source in parent and target in parent):
            raise display_exception(AssertionError, 'graph.invariant.edge_union', source=owned_capture(source), target=owned_capture(target))
        if source == target:
            continue
        first, second = chain(source), chain(target)
        shared = 0
        while shared < len(first) and shared < len(second) and first[shared] == second[shared]:
            shared += 1
        if shared == len(first) or shared == len(second):
            continue
        table = links.setdefault(first[shared - 1] if shared else None, {})
        for kid, other in ((first[shared], second[shared]), (second[shared], first[shared])):
            row = table.setdefault(kid, {})
            row[other] = row.get(other, 0) + 1
    return links


def spectral_order(kids, links):
    """A container's children along the Fiedler vector of their link graph's Laplacian, the eigenvector of the second
    smallest eigenvalue, which places linked children near each other on a line; a tiny complete graph is added so
    unlinked children and separate groups still get a place. The sign is fixed by the largest entry, ties break by
    name, and fewer than three children or no links keep name order."""
    names = sorted(kids)
    if not links or len(names) < 3:
        return names
    index = {kid: i for i, kid in enumerate(names)}
    n = len(names)
    weights = np.zeros((n, n))
    for a, row in links.items():
        for b, count in row.items():
            weights[index[a], index[b]] = count
    laplacian = np.diag(weights.sum(axis=1)) - weights + SPECTRAL_EPSILON * (n * np.eye(n) - np.ones((n, n)))
    fiedler = np.linalg.eigh(laplacian)[1][:, 1]
    if fiedler[int(np.argmax(np.abs(fiedler)))] < 0:
        fiedler = -fiedler
    order = [kid for _, kid in sorted(zip(fiedler.tolist(), names), key=lambda pair: (pair[0], pair[1]))]
    if __debug__ and not (sorted(order) == names):
        raise display_exception(AssertionError, 'graph.invariant.child_order')
    return order


def pack(order, size):
    """The rows of a container's children in the given order, each row no wider than the square root of their total
    area times the aspect, as (children, width, height) triples."""
    area = sum(size[kid][0] * size[kid][1] for kid in order)
    target = max(max(size[kid][0] for kid in order), math.sqrt(area) * PLANE_ASPECT)
    rows, row, row_width, row_height = [], [], 0.0, 0.0
    for kid in order:
        width, height = size[kid]
        if row and row_width + PLANE_GAP + width > target:
            rows.append((row, row_width, row_height))
            row, row_width, row_height = [], 0.0, 0.0
        row_width += (PLANE_GAP if row else 0.0) + width
        row_height = max(row_height, height)
        row.append(kid)
    rows.append((row, row_width, row_height))
    return rows


def cells(rows, size):
    """Each child's (left, top) inside its container's content area, the rows running as a snake so the last box of
    one row sits above the first of the next."""
    out, y = {}, 0.0
    for number, (row, _, row_height) in enumerate(rows):
        x = 0.0
        for kid in (row if number % 2 == 0 else row[::-1]):
            out[kid] = (x, y)
            x += size[kid][0] + PLANE_GAP
        y += row_height + PLANE_GAP
    return out


def polish(order, links, size):
    """Swap-improvement of a container's order, for at most POLISH_CHILDREN children with links among them: every swap
    of a linked child with another child is tried against the packed geometry and kept when the link-weighted distance
    between linked siblings' centres falls, for at most POLISH_PASSES passes or until a pass keeps none. Deterministic:
    the swaps are tried in position order and the first improvement is kept. Returns the order list, changed in place."""
    if len(order) > POLISH_CHILDREN or not any(kid in links for kid in order):
        return order
    pairs = [(a, b, count) for a, row in links.items() for b, count in row.items() if a < b]

    def cost():
        centre = {kid: (x + size[kid][0] / 2.0, y + size[kid][1] / 2.0) for kid, (x, y) in cells(pack(order, size), size).items()}
        return sum(count * math.hypot(centre[a][0] - centre[b][0], centre[a][1] - centre[b][1]) for a, b, count in pairs)

    best = cost()
    for _ in range(POLISH_PASSES):
        kept = False
        for i in range(len(order)):
            for j in range(i + 1, len(order)):
                if order[i] not in links and order[j] not in links:
                    continue
                order[i], order[j] = order[j], order[i]
                trial = cost()
                if trial < best - 1e-9:
                    best, kept = trial, True
                else:
                    order[i], order[j] = order[j], order[i]
        if not kept:
            break
    return order


def plane_metrics():
    """The plane's cell, gap, padding and header sizes, carried in the data so the page derives anchors and boxes from
    the same numbers that placed them."""
    return {"cell": PLANE_CELL, "gap": PLANE_GAP, "pad": PLANE_PAD, "header": PLANE_HEADER}


def plane(children, links):
    """The flat layout: each node gets (centre x, centre y, width, height) of its box. A leaf is one cell; a container
    packs its children's boxes in link order, spectral_order polished by polish against the packed rows, into rows no
    wider than the square root of their total area times the aspect, the rows running as a snake so the last box of
    one row sits above the first of the next; siblings never overlap, linked siblings sit near each other and every
    child lies inside its parent. The whole plane is centred on the origin."""
    size, rows_of = {}, {}

    def measure(identity):
        table = links.get(identity, {})
        kids = spectral_order(sorted(children.get(identity, [])), table)
        if not kids:
            size[identity] = (PLANE_CELL, PLANE_CELL)
            return
        for kid in kids:
            measure(kid)
        rows = pack(polish(kids, table, size), size)
        rows_of[identity] = rows
        size[identity] = (max(width for _, width, _ in rows) + 2 * PLANE_PAD,
                          sum(height for _, _, height in rows) + PLANE_GAP * (len(rows) - 1) + 2 * PLANE_PAD + PLANE_HEADER)

    boxes = {}

    def put(identity, left, top):
        width, height = size[identity]
        boxes[identity] = (left + width / 2.0, top + height / 2.0, width, height)
        for kid, (x, y) in cells(rows_of.get(identity, []), size).items():
            put(kid, left + PLANE_PAD + x, top + PLANE_PAD + PLANE_HEADER + y)

    measure(None)
    put(None, 0.0, 0.0)
    cx, cy, _, _ = boxes.pop(None)
    return {identity: (x - cx, cy - y, width, height) for identity, (x, y, width, height) in boxes.items()}
