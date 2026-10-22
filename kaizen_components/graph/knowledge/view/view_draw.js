"use strict";
/* The reticle, callouts, boxes, labels, sprites, the static layer and the overlay. Runs once per view over scope,
   which carries the install names plus doc and data, reading the names earlier files placed there at the top and
   placing its own shared names there at the end; a name a later file declares is read from scope where it is used. */
function viewDraw(scope) {
  const { ADDED, BACKWARD, BOTH, CALLOUT_FILL, CULL_MARGIN, FORWARD, GHOST, GLYPH_MIN, HOVER, KIND_STYLE, LABEL_HALO,
    LABEL_INK, LANG_COLOR, MONO, RELATION_BY_TYPE, REMOVED, SELECTED, SPRITE_LIMIT, SPRITE_MAX, STRUCTURE_COLOR, VEIL,
    addedAt, batchAdd, batchFlush, boxRect, bundlePolygon, ctx, degrees, depthScale, doc, drawGlyph, drawIcon,
    drawShape, flatRadius, flatRestEdges, index, kindAtRev, labelAtRev, linkWidth, nodeColor, nodeRadius, onStage,
    plane, planeContainer, project2d, projector, rectRun, restAlpha, root, runOnStage, sceneCache, shapeBatchAdd,
    shapeBatchFlush, state } = scope;
  /* A bracketed reticle with a soft glow around the selected node. */
  function drawReticle(g, x, y, r, color) {
    const arm = Math.max(4, r * 0.45);
    g.globalAlpha = 0.95;
    g.strokeStyle = color;
    g.lineWidth = 1.5;
    g.shadowBlur = 10;
    g.shadowColor = color;
    g.beginPath();
    g.arc(x, y, r - 1, 0, Math.PI * 2);
    g.stroke();
    g.shadowBlur = 0;
    g.beginPath();
    g.moveTo(x - r, y - r + arm); g.lineTo(x - r, y - r); g.lineTo(x - r + arm, y - r);
    g.moveTo(x + r - arm, y - r); g.lineTo(x + r, y - r); g.lineTo(x + r, y - r + arm);
    g.moveTo(x - r, y + r - arm); g.lineTo(x - r, y + r); g.lineTo(x - r + arm, y + r);
    g.moveTo(x + r - arm, y + r); g.lineTo(x + r, y + r); g.lineTo(x + r, y + r - arm);
    g.stroke();
  }

  /* A label box joined to its node by a leader line, placed away from the nearer side of the frame. */
  function drawCallout(g, p, r, color, slot, width) {
    const text = p.label + " · " + p.kind;
    g.font = "11px " + MONO;
    const measured = g.measureText(text);
    const textWidth = measured && measured.width ? measured.width : text.length * 6.6;
    const dir = p.x > width / 2 ? -1 : 1;
    const x1 = p.x + dir * (r + 4), y1 = p.y - r - 4;
    const x2 = x1 + dir * 18, y2 = y1 - 16 - slot * 24;
    const x3 = x2 + dir * (textWidth + 12);
    g.globalAlpha = 0.95;
    g.strokeStyle = color;
    g.lineWidth = 1;
    g.beginPath();
    g.moveTo(x1, y1); g.lineTo(x2, y2); g.lineTo(x3, y2);
    g.stroke();
    const left = Math.min(x2, x3), top = y2 - 17, boxWidth = Math.abs(x3 - x2);
    g.fillStyle = CALLOUT_FILL;
    g.beginPath();
    g.rect(left, top, boxWidth, 17);
    g.fill();
    g.beginPath();
    g.rect(left, top, boxWidth, 17);
    g.stroke();
    g.fillStyle = LABEL_INK;
    g.fillText(text, left + 6, top + 12);
  }

  /* In the flat view every container draws its box from its anchor at the left of the header: an open container as
     an outline holding its children, a closed one as a faint filled cell, each named in its header when the header
     has room. The fill phase draws the closed containers' fills, under the links, and the frame phase draws every
     outline and name over them and returns the ids named there so the node loop does not name them again. A box
     off the stage is skipped, the fills draw as one path per colour and the outlines as one path per colour and
     weight. */
  function drawBoxes(g, nodes, points, camera, goneIds, phase, stage) {
    const named = new Set();
    const fills = new Map();
    const strokes = new Map();
    const labels = [];
    let drawn = 0;
    for (const node of nodes) {
      if (!planeContainer(node, plane)) continue;
      const p = points.get(node.id);
      const box = boxRect(p, plane, camera.zoom);
      if (box.width < 2 || box.height < 2) continue;
      if (!onStage(box.left, box.top, box.left + box.width, box.top + box.height, stage, CULL_MARGIN)) continue;
      const open = state.expanded.has(node.id);
      const color = goneIds.has(node.id) ? REMOVED : nodeColor(node, p.kind);
      if (phase === "fill") {
        if (!open) shapeBatchAdd(fills, "rect", color, 0.14, box.left, box.top, box.width, box.height);
        continue;
      }
      batchAdd(strokes, color, open ? 0.5 : 0.7, open ? 1 : 1.2, rectRun(box.left + 0.5, box.top + 0.5, box.width, box.height));
      const r = flatRadius(node, plane, camera.zoom) || nodeRadius(node, p.kind, camera.zoom);
      const room = box.left + box.width - (p.x + r + 6);
      if (room >= 30 && box.height >= 14) {
        const label = p.label.length * 6.6 <= room ? p.label : p.label.slice(0, Math.max(1, Math.floor(room / 6.6) - 1)) + "…";
        labels.push([label, p.x + r + 4, p.y + 4, p.kind === "package"]);
        named.add(node.id);
      }
      drawn += 1;
    }
    if (phase === "fill") {
      shapeBatchFlush(g, fills);
      return named;
    }
    batchFlush(g, strokes, false);
    g.globalAlpha = 0.9;
    g.lineWidth = 3;
    g.strokeStyle = LABEL_HALO;
    g.fillStyle = LABEL_INK;
    for (const [label, x, y, strong] of labels) {
      g.font = (strong ? "600 12px" : "11px") + " \"Segoe UI\", system-ui, sans-serif";
      g.strokeText(label, x, y);
      g.fillText(label, x, y);
    }
    state.lastBoxes = drawn;
    return named;
  }

  /* A projected node's name beside it, inked over a dark halo. */
  function drawLabel(g, p, x, y, alpha) {
    g.globalAlpha = alpha;
    g.font = (p.kind === "package" ? "600 12px" : "11px") + " \"Segoe UI\", system-ui, sans-serif";
    g.lineWidth = 3;
    g.strokeStyle = LABEL_HALO;
    g.fillStyle = LABEL_INK;
    g.strokeText(p.label, x, y);
    g.fillText(p.label, x, y);
  }

  const sprites = new Map();
  /* A symbol drawn once per glyph, size, colour and band into a small offscreen canvas and stamped from there, so a
     frame of eleven thousand symbols costs one image draw each instead of every symbol's fills and strokes. The size
     rounds to half a pixel below six pixels and to a pixel above, and the store empties once it holds too many. */
  function sprite(shaded, glyph, r, fill, band) {
    const rr = Math.max(1, r < 6 ? Math.round(r * 2) / 2 : Math.round(r));
    const key = (shaded ? "g" : "i") + glyph + "|" + rr + "|" + fill + "|" + (band || "");
    let entry = sprites.get(key);
    if (entry) return entry;
    if (sprites.size >= SPRITE_LIMIT) sprites.clear();
    const ratio = root.devicePixelRatio || 1;
    const half = Math.ceil(rr * 1.5) + 2;
    const size = 2 * half;
    const image = doc.createElement("canvas");
    image.width = Math.ceil(size * ratio);
    image.height = Math.ceil(size * ratio);
    const g = image.getContext("2d");
    g.setTransform(ratio, 0, 0, ratio, 0, 0);
    (shaded ? drawGlyph : drawIcon)(g, glyph, half, half, rr, fill, band);
    entry = { image, size, half };
    sprites.set(key, entry);
    return entry;
  }

  /* The symbol of a projected node at its size: the kind's flat shape when the flat cell is too small for an icon
     or the three-dimensional glyph too small to read, else the icon or the glyph, stamped from a sprite up to the
     sprite bound and drawn in place above it. */
  function symbolOf(p, flat) {
    const style = KIND_STYLE[p.kind] || KIND_STYLE.function;
    const icon = flat && p.icon;
    if (!icon && (flat || p.r < GLYPH_MIN)) return { shape: style.shape, icon: false };
    const band = p.kind === "file" ? LANG_COLOR[p.node.lang] || null : null;
    if (p.r > SPRITE_MAX) return { glyph: style.glyph, shaded: !flat, band, icon };
    return { sprite: sprite(!flat, style.glyph, p.r, p.fill, band), icon };
  }

  /* Draws a symbol at its node: a stamp from its sprite, a glyph or icon drawn in place, or the flat shape. */
  function stampSymbol(g, symbol, p, alpha) {
    g.globalAlpha = alpha;
    if (symbol.sprite) {
      g.drawImage(symbol.sprite.image, Math.round(p.x - symbol.sprite.half), Math.round(p.y - symbol.sprite.half), symbol.sprite.size, symbol.sprite.size);
    } else if (symbol.glyph) {
      (symbol.shaded ? drawGlyph : drawIcon)(g, symbol.glyph, p.x, p.y, p.r, p.fill, symbol.band);
    } else {
      g.fillStyle = p.fill;
      drawShape(g, symbol.shape, p.x, p.y, p.r);
    }
  }

  const polygons = new Map();
  /* The control polygon of a flat link in plane units, computed once per pair of ends. */
  function polygon(s, t) {
    const key = s + "\u0001" + t;
    let pts = polygons.get(key);
    if (!pts) {
      pts = bundlePolygon(s, t, index, plane);
      polygons.set(key, pts);
    }
    return pts;
  }
  const planeRun = (edge, camera) => polygon(edge.s, edge.t).map((pt) => project2d(pt, camera));

  let restCache = { scene: null, edges: [] };
  /* The flat view's rest layer of a scene, computed once per scene. */
  function restLayer(sc, allEdges) {
    if (restCache.scene !== sc) restCache = { scene: sc, edges: flatRestEdges(allEdges, index) };
    return restCache.edges;
  }

  /* The static layer: everything that does not move with the pointer, drawn into an offscreen canvas only when the
     scene, the camera, the view, the labels switch or the stage changed, and copied to the stage on every frame. */
  const layer = { canvas: doc.createElement("canvas"), ctx: null, key: null, frame: null, camera: null, flat: false, points: new Map(), named: null, scene: null, allEdges: [], counts: null };
  layer.ctx = layer.canvas.getContext("2d");

  const frameKey = (rect) => [sceneCache.key, state.mode, state.labels ? 1 : 0, rect.width, rect.height, root.devicePixelRatio || 1].join("|");
  const cameraKey = (camera) => (state.mode === "3d" ? [camera.yaw, camera.pitch] : []).concat([camera.zoom, camera.panX, camera.panY, camera.cx, camera.cy]).join("|");

  /* Draws the static layer. Every shown node is projected, for the hit test and the overlay, with the kind and the
     label it held at the revision drawn, but a node, box or link off the stage is not drawn; links stroke in batches
     by colour, opacity and width, small nodes fill in batches by shape and colour, and symbols stamp from sprites. */
  function drawStatic(sc, camera, rect, frameId, key) {
    const ratio = root.devicePixelRatio || 1;
    const width = Math.max(1, Math.round(rect.width * ratio)), height = Math.max(1, Math.round(rect.height * ratio));
    if (layer.canvas.width !== width || layer.canvas.height !== height) {
      layer.canvas.width = width;
      layer.canvas.height = height;
    }
    const g = layer.ctx;
    g.setTransform(ratio, 0, 0, ratio, 0, 0);
    g.clearRect(0, 0, rect.width, rect.height);
    const project = projector();
    const { shown, gone, edges, goneEdges, structure, nb, changes } = sc;
    const goneIds = new Set(gone.map((node) => node.id));
    const points = new Map();
    let minDepth = Infinity, maxDepth = -Infinity;
    const allNodes = shown.concat(gone);
    for (const node of allNodes) {
      const p = project(node, camera);
      p.node = node;
      p.kind = kindAtRev(node);
      p.label = labelAtRev(node);
      points.set(node.id, p);
      if (p.depth < minDepth) minDepth = p.depth;
      if (p.depth > maxDepth) maxDepth = p.depth;
    }
    const span = Math.max(1e-6, maxDepth - minDepth);
    const flat = state.mode === "2d";
    const cue = (depth) => flat ? 1 : 0.35 + 0.65 * (depth - minDepth) / span;
    const scale = (depth) => flat ? 1 : depthScale(depth, minDepth, maxDepth);
    /* A selection kept in view, under a filter, lights its own links and hides nothing. */
    const lit = !nb && state.selected !== null && points.has(state.selected) ? state.selected : null;
    const counts = { nodes: shown.length, edges: edges.length, addedNodes: 0, removedNodes: gone.length, addedEdges: 0, removedEdges: goneEdges.length, icons: 0, drawnNodes: 0, drawnLinks: 0 };
    const batches = new Map();
    if (flat) drawBoxes(g, allNodes, points, camera, goneIds, "fill", rect);
    const allEdges = edges.concat(goneEdges);
    for (const edge of structure) {
      const a = points.get(edge.s), b = points.get(edge.t);
      if (!runOnStage([a, b], rect, CULL_MARGIN)) continue;
      batchAdd(batches, STRUCTURE_COLOR, (changes ? GHOST : 0.35) * cue((a.depth + b.depth) / 2), 0.6, [a, b]);
    }
    batchFlush(g, batches, false);
    /* Flat links draw as curves bundled along the containment chain of their ends; at rest, outside the change view
       and a selection's neighbourhood, the links between symbols draw once per pair of files, and a selection's own
       links draw exactly on top of them. */
    const bundled = flat && !changes && !nb;
    const restEdges = bundled ? restLayer(sc, allEdges) : allEdges;
    state.lastBundles = bundled ? restEdges.reduce((n, edge) => n + (edge.files ? 1 : 0), 0) : 0;
    const rest = restAlpha(restEdges.length);
    const touches = (edge, id) => edge.s === id || edge.t === id;
    for (const edge of restEdges) {
      const a = points.get(edge.s), b = points.get(edge.t);
      if (!a || !b) continue;
      let color = RELATION_BY_TYPE[edge.type].color;
      let alpha = rest;
      if (nb) {
        const onForward = nb.forward.has(edge.s) && nb.forward.get(edge.t) === nb.forward.get(edge.s) + 1;
        const onBackward = nb.backward.has(edge.t) && nb.backward.get(edge.s) === nb.backward.get(edge.t) + 1;
        alpha = onForward || onBackward ? 0.95 : 0.3;
      } else if (lit !== null && !bundled && touches(edge, lit)) {
        alpha = 0.95;
      }
      if (changes) {
        if (edge.gone) { color = REMOVED; alpha = 0.9; }
        else if (edge.added === edge.count) { color = ADDED; alpha = 0.95; counts.addedEdges += 1; }
        else { alpha = GHOST; }
      }
      const run = flat ? planeRun(edge, camera) : [a, b];
      if (!runOnStage(run, rect, CULL_MARGIN)) continue;
      if (!flat) alpha *= cue((a.depth + b.depth) / 2);
      batchAdd(batches, color, alpha, linkWidth(edge), run);
      counts.drawnLinks += 1;
    }
    batchFlush(g, batches, flat);
    if (bundled && lit !== null) {
      for (const edge of allEdges) {
        if (touches(edge, lit) && points.has(edge.s) && points.has(edge.t)) batchAdd(batches, RELATION_BY_TYPE[edge.type].color, 0.95, linkWidth(edge), planeRun(edge, camera));
      }
      batchFlush(g, batches, true);
    }
    const named = flat ? drawBoxes(g, allNodes, points, camera, goneIds, "frame", rect) : null;
    const ordered = Array.from(points.values()).sort((p, q) => p.depth - q.depth);
    state.projected = ordered;
    const labelAll = state.labels && ordered.length <= 80;
    const shapes = new Map();
    const stamps = [];
    const decor = [];
    for (const p of ordered) {
      const node = p.node;
      const style = KIND_STYLE[p.kind] || KIND_STYLE.function;
      const iconR = flat ? flatRadius(node, plane, camera.zoom) : null;
      const r = iconR !== null ? iconR : nodeRadius(node, p.kind, camera.zoom) * scale(p.depth);
      let alpha = cue(p.depth);
      let ring = null;
      let fill = style.color;
      if (nb) {
        if (node.id === state.selected) ring = SELECTED;
        else if (nb.forward.has(node.id) && nb.backward.has(node.id)) ring = BOTH;
        else if (nb.forward.has(node.id)) ring = FORWARD;
        else ring = BACKWARD;
      }
      const removed = goneIds.has(node.id);
      const added = changes && !removed && addedAt(node, state.rev);
      if (changes) {
        if (removed) { ring = REMOVED; fill = REMOVED; alpha = Math.max(alpha, 0.8); }
        else if (added) { counts.addedNodes += 1; ring = ADDED; alpha = Math.max(alpha, 0.8); }
        else if (node.id !== state.selected) alpha *= GHOST / 0.35;
      }
      p.r = r;
      p.icon = iconR !== null;
      p.fill = fill;
      p.alpha = Math.max(0.03, Math.min(1, alpha));
      if (!onStage(p.x - r, p.y - r, p.x + r, p.y + r, rect, CULL_MARGIN)) continue;
      counts.drawnNodes += 1;
      const symbol = symbolOf(p, flat);
      if (symbol.shape) {
        shapeBatchAdd(shapes, symbol.shape, fill, p.alpha, p.x, p.y, r, r);
      } else {
        stamps.push([symbol, p]);
        if (symbol.icon) counts.icons += 1;
      }
      const changed = changes && (added || removed);
      const wantLabel = state.labels && node.id !== state.selected && !(named !== null && named.has(node.id)) && camera.zoom >= 0.3 && (labelAll || (p.kind === "package" && node.parent === null) || (changed && counts.addedNodes + counts.removedNodes <= 120));
      if (ring !== null || wantLabel || node.id === state.selected) decor.push({ p, ring, label: wantLabel });
    }
    shapeBatchFlush(g, shapes);
    for (const [symbol, p] of stamps) stampSymbol(g, symbol, p, p.alpha);
    for (const { p, ring, label } of decor) {
      if (p.node.id === state.selected) {
        drawReticle(g, p.x, p.y, p.r + 5, ring || SELECTED);
      } else if (ring) {
        g.globalAlpha = Math.max(0.3, Math.min(1, p.alpha * 1.5));
        g.strokeStyle = ring;
        g.lineWidth = 1.5;
        g.beginPath();
        g.arc(p.x, p.y, p.r + 3, 0, Math.PI * 2);
        g.stroke();
      }
      if (label) drawLabel(g, p, p.x + p.r + 4, p.y + 4, Math.max(0.35, Math.min(1, p.alpha * 1.5)));
    }
    g.globalAlpha = 1;
    layer.key = key;
    layer.frame = frameId;
    layer.camera = { zoom: camera.zoom, panX: camera.panX, panY: camera.panY, cx: camera.cx, cy: camera.cy };
    layer.flat = flat;
    layer.points = points;
    layer.named = named;
    layer.scene = sc;
    layer.allEdges = allEdges;
    layer.counts = counts;
    state.lastIcons = counts.icons;
    state.lastCounts = counts;
    state.lastStatic += 1;
    state.degrees = degrees(edges);
  }

  /* The last static layer moved and scaled to the current flat camera, drawn while a wheel, pinch or pan gesture
     runs; the layer redraws once the gesture settles. */
  function blitLayer(camera, rect) {
    const from = layer.camera;
    const s = camera.zoom / from.zoom;
    ctx.globalAlpha = 1;
    ctx.clearRect(0, 0, rect.width, rect.height);
    ctx.drawImage(layer.canvas, camera.cx + camera.panX - (from.cx + from.panX) * s, camera.cy + camera.panY - (from.cy + from.panY) * s, rect.width * s, rect.height * s);
    state.lastBlit += 1;
  }

  /* What moves with the pointer draws over the static layer: under a hover, a veil over everything, then the hovered
     node's own links to their exact ends, its neighbours with their names and its ring; and the callouts of the
     selected and hovered nodes. */
  function drawOverlay(camera, rect) {
    const { points, allEdges, flat, named } = layer;
    const nb = layer.scene.nb;
    const focus = !nb && state.hovered !== null && points.has(state.hovered) ? state.hovered : null;
    if (focus !== null) {
      ctx.globalAlpha = VEIL;
      ctx.fillStyle = LABEL_HALO;
      ctx.fillRect(0, 0, rect.width, rect.height);
      const adjacent = new Set([focus]);
      const batches = new Map();
      for (const edge of allEdges) {
        if (edge.s !== focus && edge.t !== focus) continue;
        adjacent.add(edge.s === focus ? edge.t : edge.s);
        const a = points.get(edge.s), b = points.get(edge.t);
        if (!a || !b) continue;
        batchAdd(batches, RELATION_BY_TYPE[edge.type].color, 0.95, linkWidth(edge), flat ? planeRun(edge, camera) : [a, b]);
      }
      batchFlush(ctx, batches, flat);
      const labels = state.labels && adjacent.size <= 60 && camera.zoom >= 0.3;
      for (const id of adjacent) {
        const p = points.get(id);
        if (!p) continue;
        stampSymbol(ctx, symbolOf(p, flat), p, 1);
        if (id === focus) {
          ctx.globalAlpha = 1;
          ctx.strokeStyle = HOVER;
          ctx.lineWidth = 1.5;
          ctx.beginPath();
          ctx.arc(p.x, p.y, p.r + 3, 0, Math.PI * 2);
          ctx.stroke();
        } else if (id === state.selected) {
          drawReticle(ctx, p.x, p.y, p.r + 5, SELECTED);
        }
        if (labels && id !== focus && id !== state.selected && !(named !== null && named.has(id))) drawLabel(ctx, p, p.x + p.r + 4, p.y + 4, 1);
      }
    }
    let callouts = 0;
    const focalIds = state.hovered !== null && state.hovered !== state.selected ? [state.selected, state.hovered] : [state.selected];
    for (const id of focalIds) {
      const p = id !== null ? points.get(id) : undefined;
      if (!p) continue;
      drawCallout(ctx, p, p.r || nodeRadius(p.node, p.kind, camera.zoom), id === state.selected ? SELECTED : HOVER, callouts, rect.width);
      callouts += 1;
    }
    state.lastCallouts = callouts;
    ctx.globalAlpha = 1;
  }
  Object.assign(scope, { blitLayer, cameraKey, drawOverlay, drawStatic, frameKey, layer, sprites });
}
