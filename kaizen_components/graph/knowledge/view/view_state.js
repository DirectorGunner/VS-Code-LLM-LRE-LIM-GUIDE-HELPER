"use strict";
/* The start of a view over one document and its data: the state, its helpers, the frame scheduling and the scene
   cache. Runs once per view over scope, which carries the install names plus doc and data, reading the names earlier
   files placed there at the top and placing its own shared names there at the end; a name a later file declares is
   read from scope where it is used. */
function viewState(scope) {
  const { KIND_STYLE, PANEL_DEFAULT, RELATIONS, ZOOM_MIN, ZOOM_MIN_FLAT, aliveAt, asFilter, buildIndex, data, doc,
    formatStamp, kindAt, labelAt, neighbourhood, planeAnchor, project2d, project3d, rollupEdges, root, shownNodes,
    structureEdges, textAt, vanishedNodes } = scope;
  const index = buildIndex(data);
  const plane = data.plane;
  if (!plane) throw new Error("graph data carries no plane metrics");
  const canvas = doc.getElementById("view");
  const ctx = canvas.getContext("2d");
  const packages = () => new Set(data.nodes.filter((n) => n.kind === "package").map((n) => n.id));
  const state = {
    mode: "3d",
    rev: data.revisions.length,
    expanded: new Set(),
    kinds: new Set(Object.keys(KIND_STYLE)),
    langs: new Set(Object.keys(data.stats.langs)),
    types: new Set(RELATIONS.map((r) => r.type)),
    structure: true,
    labels: true,
    selected: null,
    hovered: null,
    filter: "",
    regex: false,
    query: null,
    frameMs: [],
    periodMs: [],
    lastFrameStamp: 0,
    depth: 2,
    cycling: false,
    rotate: true,
    changes: false,
    lastTick: 0,
    cam3: { yaw: 0.6, pitch: 0.35, zoom: 1.4, panX: 0, panY: 0, cx: 0, cy: 0 },
    cam2: { zoom: 0.9, panX: 0, panY: 0, cx: 0, cy: 0 },
    drag: null,
    dirty: false,
    projected: [],
    degrees: new Map(),
    lastCounts: null,
    panels: {},
    panelUser: false,
    level: "wide",
    pinch: null,
    panelCollapsed: false,
    panelHeight: PANEL_DEFAULT,
    panelDrag: null,
    lastCallouts: 0,
    lastBoxes: 0,
    lastIcons: 0,
    lastBundles: 0,
    lastStatic: 0,
    lastBlit: 0,
    gesture: false,
    settle: null,
    pointer: null,
    rehover: false,
    history: { back: [], forward: [] },
    evidence: null,
    lists: new Map(),
    panelVersion: 0,
    longIntervals: 0,
    measure: null,
    measureReport: null
  };
  const chips = { types: [], langs: [], kinds: [] };
  const langCount = Object.keys(data.stats.langs).length;
  const rootStyle = doc.documentElement && doc.documentElement.style ? doc.documentElement.style : null;

  const el = (id) => doc.getElementById(id);
  const cam = () => state.mode === "3d" ? state.cam3 : state.cam2;
  const floorOf = () => state.mode === "2d" ? ZOOM_MIN_FLAT : ZOOM_MIN;
  const projector = () => state.mode === "3d" ? project3d : (node, camera) => project2d(planeAnchor(node, plane), camera);
  const revLabel = () => {
    const r = data.revisions[state.rev - 1];
    return "revision " + r.rev + "/" + data.revisions.length + " · " + r.label + " · " + formatStamp(r.time);
  };
  const files = () => new Set(data.nodes.filter((n) => n.kind === "file").map((n) => n.id));
  /* The details panel rebuilds when the scene or its own state changed: a list opened further, evidence chosen, the
     history moved or a report arrived. */
  const bumpPanel = () => { state.panelVersion += 1; markDirty(); };
  /* The revision a node's text, kind and label read at while the current revision shows: the current revision, or
     for a node it removed the revision before, whose text the change view draws at the node's last position; every
     surface that names or draws a node reads it through these. */
  const heldRev = (node) => (state.rev > 1 && !aliveAt(node, state.rev) && aliveAt(node, state.rev - 1) ? state.rev - 1 : state.rev);
  const textAtRev = (node) => textAt(node, heldRev(node));
  const kindAtRev = (node) => kindAt(node, heldRev(node));
  const labelAtRev = (node) => labelAt(node, heldRev(node));
  const revName = (rev) => { const r = data.revisions[rev - 1]; return "revision " + r.rev + " (" + r.label + ")"; };

  function markDirty() {
    if (!state.dirty) {
      state.dirty = true;
      root.requestAnimationFrame(frame);
    }
  }

  /* A frame, and after a gesture settled a fresh look at what lies under the still pointer. */
  function frame() {
    state.dirty = false;
    scope.render();
    if (state.rehover) {
      state.rehover = false;
      if (state.pointer && !state.drag && !state.gesture) {
        const hovered = scope.hitTest(state.pointer.x, state.pointer.y);
        if (hovered !== state.hovered) {
          state.hovered = hovered;
          scope.render();
        }
      }
    }
  }

  function resize() {
    const rect = canvas.getBoundingClientRect();
    const ratio = root.devicePixelRatio || 1;
    canvas.width = Math.max(1, Math.round(rect.width * ratio));
    canvas.height = Math.max(1, Math.round(rect.height * ratio));
    ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
    state.cam3.cx = state.cam2.cx = rect.width / 2;
    state.cam3.cy = state.cam2.cy = rect.height / 2;
    markDirty();
  }

  /* The nodes and edges to draw at the current state: shown nodes and rolled-up relationship edges; in the change
     view also what this revision removed, drawn at its last position; and when a node is selected with no filter
     held only its neighbourhood within the depth, while under a filter every match stays in view and the selection
     lights its links instead. Only the Show changes box opens the change view; play steps the revisions in whatever
     view is set. Revision 1 has no previous revision, so the change view shows it as a baseline. The scene is
     computed once per state and reused until any input of it changes. */
  const sceneCache = { key: null, value: null };
  const sceneKey = () => [state.rev, state.changes ? 1 : 0, state.selected === null ? "" : state.selected, state.depth, state.filter, state.regex ? 1 : 0, state.structure ? 1 : 0, Array.from(state.kinds).join(","), Array.from(state.langs).join(","), Array.from(state.types).join(","), state.expanded.size, Array.from(state.expanded).join("\u0001")].join("|");
  function scene() {
    const key = sceneKey();
    if (sceneCache.key === key) return sceneCache.value;
    const changes = state.changes && state.rev > 1;
    const active = asFilter(state.query);
    let shown = shownNodes(data, index, state.expanded, state.kinds, state.langs, state.rev, active);
    let edges = rollupEdges(data, index, state.expanded, state.kinds, state.langs, state.rev, state.types, false, active);
    let gone = changes ? vanishedNodes(data, index, state.expanded, state.kinds, state.langs, state.rev, active) : [];
    let goneEdges = changes ? rollupEdges(data, index, state.expanded, state.kinds, state.langs, state.rev, state.types, true, active) : [];
    let nb = null;
    const present = (node) => node.id === state.selected;
    if (state.selected !== null && active === null && (shown.some(present) || gone.some(present))) {
      nb = neighbourhood(edges.concat(goneEdges), state.selected, state.depth);
      const keep = (id) => nb.forward.has(id) || nb.backward.has(id);
      shown = shown.filter((node) => keep(node.id));
      gone = gone.filter((node) => keep(node.id));
      edges = edges.filter((edge) => keep(edge.s) && keep(edge.t));
      goneEdges = goneEdges.filter((edge) => keep(edge.s) && keep(edge.t));
    }
    const structure = state.structure ? structureEdges(shown.concat(gone), index) : [];
    const value = { shown, gone, edges, goneEdges, structure, nb, changes, baseline: state.changes && state.rev <= 1 };
    sceneCache.key = key;
    sceneCache.value = value;
    return value;
  }
  Object.assign(scope, { bumpPanel, cam, canvas, chips, ctx, el, files, floorOf, heldRev, index, kindAtRev,
    labelAtRev, langCount, markDirty, packages, plane, projector, resize, revLabel, revName, rootStyle, scene,
    sceneCache, state, textAtRev });
}
