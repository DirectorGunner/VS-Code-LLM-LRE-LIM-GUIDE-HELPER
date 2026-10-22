"use strict";
/* Camera fitting, the flat plane's boxes and anchors, bundle polygons, rest edges, responsive levels, and small
   numeric helpers. Runs once at install over env, reading the names earlier files placed there at the top and placing
   its own shared names there at the end. */
function graphPlane(env) {
  const { BUNDLE, REST_LINKS, ZOOM_MAX, ZOOM_MIN, chainDown } = env;
  /* The zoom and pan that fit unit-projected points, taken at zoom 1 with no pan relative to the canvas centre, into
     a canvas of the given size with a margin on every side; floor is the view's zoom floor, ZOOM_MIN unless given. */
  function fitCamera(points, width, height, margin, floor) {
    if (!points.length) return null;
    let minX = Infinity, maxX = -Infinity, minY = Infinity, maxY = -Infinity;
    for (const p of points) {
      if (p.x < minX) minX = p.x;
      if (p.x > maxX) maxX = p.x;
      if (p.y < minY) minY = p.y;
      if (p.y > maxY) maxY = p.y;
    }
    const spanX = Math.max(1e-6, maxX - minX);
    const spanY = Math.max(1e-6, maxY - minY);
    const zoom = Math.max(floor === undefined ? ZOOM_MIN : floor, Math.min(ZOOM_MAX, Math.min((width - 2 * margin) / spanX, (height - 2 * margin) / spanY)));
    return { zoom, panX: -((minX + maxX) / 2) * zoom, panY: -((minY + maxY) / 2) * zoom };
  }

  /* The plane boxes of the given nodes as {id, left, right, top, bottom} in plane units, y up. */
  function planeBoxes(nodes) {
    return nodes.map((node) => ({ id: node.id, left: node.x2 - node.w2 / 2, right: node.x2 + node.w2 / 2, top: node.y2 + node.h2 / 2, bottom: node.y2 - node.h2 / 2 }));
  }

  /* Every pair of the given boxes that overlaps, at most limit pairs. */
  function overlappingBoxes(boxes, limit) {
    const sorted = boxes.slice().sort((a, b) => a.left - b.left);
    const hits = [];
    for (let i = 0; i < sorted.length && hits.length < limit; i += 1) {
      for (let j = i + 1; j < sorted.length && sorted[j].left < sorted[i].right; j += 1) {
        if (sorted[j].bottom < sorted[i].top && sorted[j].top > sorted[i].bottom) hits.push([sorted[i].id, sorted[j].id]);
      }
    }
    return hits;
  }

  /* Whether the inner box lies inside the outer one. */
  function boxInside(inner, outer) {
    return inner.left >= outer.left - 1e-6 && inner.right <= outer.right + 1e-6 && inner.top <= outer.top + 1e-6 && inner.bottom >= outer.bottom - 1e-6;
  }

  /* Whether a plane box holds children: a leaf box is exactly one cell, so any taller box is a container. */
  function planeContainer(node, plane) {
    return node.h2 > plane.cell;
  }

  /* Where a node sits in the flat view: a leaf at its box centre, a container at the left of its box header. */
  function planeAnchor(node, plane) {
    if (!planeContainer(node, plane)) return { x2: node.x2, y2: node.y2 };
    return { x2: node.x2 - node.w2 / 2 + plane.pad + plane.cell / 2, y2: node.y2 + node.h2 / 2 - (plane.pad + plane.header) / 2 };
  }

  /* The screen rectangle of a container's box from its projected anchor. */
  function boxRect(p, plane, zoom) {
    return { left: p.x - (plane.pad + plane.cell / 2) * zoom, top: p.y - (plane.pad + plane.header) / 2 * zoom, width: p.node.w2 * zoom, height: p.node.h2 * zoom };
  }

  /* The id of the smallest container box under a screen point, or null. */
  function boxAt(points, x, y, plane, zoom) {
    let best = null, bestArea = Infinity;
    for (const p of points) {
      if (!planeContainer(p.node, plane)) continue;
      const rect = boxRect(p, plane, zoom);
      if (x < rect.left || x > rect.left + rect.width || y < rect.top || y > rect.top + rect.height) continue;
      const area = rect.width * rect.height;
      if (area < bestArea) { best = p.node.id; bestArea = area; }
    }
    return best;
  }

  /* The control polygon of a flat link in plane units: the source anchor, the box centres of its ancestors up to the
     branch under the lowest common ancestor, the same down the target's side, and the target anchor. The common
     ancestor itself joins only when one end holds the other or the polygon would otherwise have two points, a link
     between two children of one container, so long links do not all cross their container's middle. Every inner
     point is pulled toward the straight line between the ends by 1 - BUNDLE, and links that share ancestors share
     their inner points, so they draw as one bundle. */
  function bundlePolygon(s, t, index, plane) {
    const first = chainDown(s, index), second = chainDown(t, index);
    let shared = 0;
    while (shared < first.length && shared < second.length && first[shared] === second[shared]) shared += 1;
    const ids = [];
    for (let i = first.length - 1; i >= shared; i -= 1) ids.push(first[i]);
    if (shared > 0 && (shared === first.length || shared === second.length || first.length + second.length - 2 * shared <= 2)) ids.push(first[shared - 1]);
    for (let i = shared; i < second.length; i += 1) ids.push(second[i]);
    const end = ids.length - 1;
    const points = ids.map((id, i) => {
      const node = index.byId.get(id);
      if (i === 0 || i === end) { const a = planeAnchor(node, plane); return { x2: a.x2, y2: a.y2 }; }
      return { x2: node.x2, y2: node.y2 };
    });
    const a = points[0], b = points[end];
    for (let i = 1; i < end; i += 1) {
      const f = i / end;
      points[i] = { x2: BUNDLE * points[i].x2 + (1 - BUNDLE) * (a.x2 + f * (b.x2 - a.x2)), y2: BUNDLE * points[i].y2 + (1 - BUNDLE) * (a.y2 + f * (b.y2 - a.y2)) };
    }
    return points;
  }

  /* The flat view's links at rest: every rolled-up link with a class, function or section at either end is counted
     once per pair of the files, or packages, that hold its ends, so a pair of files draws one bundle however many of
     their symbols link across; a link inside one file, or one already between files or packages, stays as it is. */
  function flatRestEdges(edges, index) {
    const holder = (id) => {
      let current = id;
      while (current !== null) {
        const node = index.byId.get(current);
        if (node.kind === "file" || node.kind === "package") return current;
        current = node.parent;
      }
      return id;
    };
    const kept = [];
    const agg = new Map();
    for (const edge of edges) {
      const s = holder(edge.s), t = holder(edge.t);
      if (s === t || (s === edge.s && t === edge.t)) { kept.push(edge); continue; }
      const key = s + "\u0001" + t + "\u0001" + edge.type;
      const current = agg.get(key);
      if (current) { current.count += edge.count; current.added += edge.added; }
      else agg.set(key, { s, t, type: edge.type, count: edge.count, added: edge.added, gone: edge.gone, files: true });
    }
    return kept.concat(Array.from(agg.values()));
  }

  /* The layout level of a stage size: wide opens every panel, medium keeps the ones a first look needs, narrow keeps
     only the transport. */
  function responsiveLevel(width, height) {
    if (width >= 1100 && height >= 700) return "wide";
    if (width >= 760 && height >= 520) return "medium";
    return "narrow";
  }

  /* Which overlay panels start open at a level; details is the panel under the graph. */
  function defaultPanels(level) {
    const wide = level === "wide", roomy = level !== "narrow";
    return { time: true, kinds: roomy, langs: wide, rels: wide, find: roomy, marks: wide, help: wide, view: roomy, level: roomy, details: roomy };
  }

  /* The median of a list of numbers, the mean of the two middle values for an even count, zero for none. */
  function median(values) {
    const sorted = values.slice().sort((a, b) => a - b);
    if (!sorted.length) return 0;
    const mid = sorted.length >> 1;
    return sorted.length % 2 ? sorted[mid] : (sorted[mid - 1] + sorted[mid]) / 2;
  }

  /* A revision stamp as the owner asked to read it: the date, a colon, then hours and minutes. */
  function formatStamp(iso) {
    return iso.slice(0, 16).replace("T", ":");
  }

  /* Glyph scale by depth in the three-dimensional view: the nearest nodes draw larger than the farthest. */
  function depthScale(depth, minDepth, maxDepth) {
    return 0.6 + 0.8 * (depth - minDepth) / Math.max(1e-6, maxDepth - minDepth);
  }

  /* Link opacity at rest falls with the link count, so a dense level reads as a haze until a node is hovered or
     selected. */
  function restAlpha(count) {
    return Math.max(0.1, Math.min(0.5, REST_LINKS / Math.max(1, count)));
  }

  const SHADES = new Map();
  /* A hex colour scaled toward white above one or toward black below one, cached per pair. */
  function shade(hex, factor) {
    const key = hex + factor;
    let out = SHADES.get(key);
    if (out === undefined) {
      const n = parseInt(hex.slice(1), 16);
      const mix = (v) => Math.max(0, Math.min(255, Math.round(factor >= 1 ? v + (255 - v) * (factor - 1) : v * factor)));
      out = "rgb(" + mix(n >> 16) + "," + mix((n >> 8) & 255) + "," + mix(n & 255) + ")";
      SHADES.set(key, out);
    }
    return out;
  }
  Object.assign(env, { boxAt, boxInside, boxRect, bundlePolygon, defaultPanels, depthScale, fitCamera, flatRestEdges,
    formatStamp, median, overlappingBoxes, planeAnchor, planeBoxes, planeContainer, responsiveLevel, restAlpha, shade });
}
