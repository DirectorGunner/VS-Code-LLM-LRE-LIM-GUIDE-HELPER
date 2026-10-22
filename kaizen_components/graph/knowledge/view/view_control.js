"use strict";
/* Selection with its history, expansion, modes, revisions, fitting, gestures, the play loop, hit testing, panels and
   dragging. Runs once per view over scope, which carries the install names plus doc and data, reading the names
   earlier files placed there at the top and placing its own shared names there at the end; a name a later file
   declares is read from scope where it is used. */
function viewControl(scope) {
  const { CYCLE_MS, DOCK_GAP, DT_MAX, FIT_MARGIN, HISTORY_LIMIT, LONG_INTERVAL_MS, PANEL_KEYS, PANEL_MIN, ROTATE_RATE,
    SETTLE_MS, boxAt, bumpPanel, cam, canvas, data, defaultPanels, el, fitCamera, floorOf, index, markDirty,
    nodeRadius, plane, planeBoxes, projector, pushTiming, responsiveLevel, root, rootStyle, scene, state } = scope;
  function revealAncestors(id) {
    let current = index.byId.get(id).parent;
    while (current !== null) {
      state.expanded.add(current);
      current = index.byId.get(current).parent;
    }
  }

  /* The history: every selection and every revision set by hand pushes the place left behind, so Back returns
     through an investigation and Forward retraces it; the play loop steps revisions without touching it. A place is
     the selection, the revision and the evidence open in the panel. */
  const place = () => ({ selected: state.selected, rev: state.rev, evidence: state.evidence });
  function remember() {
    state.history.back.push(place());
    if (state.history.back.length > HISTORY_LIMIT) state.history.back.shift();
    state.history.forward.length = 0;
  }
  function restore(p) {
    state.selected = p.selected;
    state.rev = p.rev;
    state.evidence = p.evidence;
    if (p.selected !== null) revealAncestors(p.selected);
    bumpPanel();
  }
  function goBack() {
    if (!state.history.back.length) return false;
    state.history.forward.push(place());
    restore(state.history.back.pop());
    return true;
  }
  function goForward() {
    if (!state.history.forward.length) return false;
    state.history.back.push(place());
    restore(state.history.forward.pop());
    return true;
  }

  function select(id, centre) {
    if (id !== state.selected) remember();
    state.selected = id;
    state.evidence = null;
    if (id !== null) {
      revealAncestors(id);
      if (centre) {
        const camera = cam();
        const p = projector()(index.byId.get(id), camera);
        camera.panX += camera.cx - p.x;
        camera.panY += camera.cy - p.y;
      }
    }
    bumpPanel();
  }

  function toggleExpand(id) {
    if (!(index.children.get(id) || []).length) return;
    if (state.expanded.has(id)) {
      const stack = [id];
      while (stack.length) {
        const current = stack.pop();
        state.expanded.delete(current);
        for (const child of index.children.get(current) || []) if (state.expanded.has(child)) stack.push(child);
      }
    } else {
      state.expanded.add(id);
    }
    markDirty();
  }

  function setMode(mode) {
    const changed = state.mode !== mode;
    state.mode = mode;
    el("mode-3d").className = mode === "3d" ? "btn active" : "btn";
    el("mode-2d").className = mode === "2d" ? "btn active" : "btn";
    if (changed && mode === "2d") fitView(); else markDirty();
  }

  function setRev(rev) {
    const next = Math.max(1, Math.min(data.revisions.length, rev));
    if (next !== state.rev) {
      remember();
      state.rev = next;
    }
    markDirty();
  }

  /* Fit the shown nodes, and in the flat view their boxes, into the free area between the docks. */
  function fitView() {
    const camera = cam();
    const unit = Object.assign({}, camera, { zoom: 1, panX: 0, panY: 0, cx: 0, cy: 0 });
    const { shown, gone } = scene();
    const rect = canvas.getBoundingClientRect();
    const safe = safeArea();
    const nodes = shown.concat(gone);
    const targets = state.mode === "2d"
      ? planeBoxes(nodes).flatMap((box) => [{ x: box.left, y: -box.top }, { x: box.right, y: -box.bottom }])
      : nodes.map((node) => projector()(node, unit));
    const fit = fitCamera(targets, safe.width, safe.height, FIT_MARGIN, floorOf());
    if (fit) {
      camera.zoom = fit.zoom;
      camera.panX = fit.panX + (safe.left + safe.width / 2) - rect.width / 2;
      camera.panY = fit.panY + (safe.top + safe.height / 2) - rect.height / 2;
      markDirty();
    }
  }

  /* A wheel, pinch or pan in the flat view starts a gesture: frames copy the drawn layer moved and scaled until no
     event has come for the settle delay, then the layer redraws and the hover is read again under the pointer. */
  function beginGesture() {
    if (state.mode !== "2d") return;
    state.gesture = true;
    if (state.settle !== null) root.clearTimeout(state.settle);
    state.settle = root.setTimeout(settleGesture, SETTLE_MS);
  }

  function settleGesture() {
    state.settle = null;
    state.gesture = false;
    state.rehover = true;
    markDirty();
  }

  /* The play loop: the revision advances every interval, the three-dimensional view turns by the elapsed time while
     rotation is on, and a frame draws only when one of them moved; the view itself stays as set. The interval since
     the previous callback is kept for the readout and counted when long; the turn uses that interval clamped, so a
     callback that resumes after a suspended tab or a stall turns the view by at most the clamp and never jumps. */
  function cycleFrame(timestamp) {
    if (!state.cycling) return;
    let dt = 0;
    if (state.lastFrameStamp > 0) {
      const interval = timestamp - state.lastFrameStamp;
      pushTiming(state.periodMs, interval);
      if (interval > LONG_INTERVAL_MS) state.longIntervals += 1;
      dt = Math.min(DT_MAX, Math.max(0, interval));
    }
    state.lastFrameStamp = timestamp;
    let moved = false;
    if (timestamp - state.lastTick >= CYCLE_MS) {
      state.lastTick = timestamp;
      state.rev = state.rev % data.revisions.length + 1;
      moved = true;
    }
    if (state.rotate && state.mode === "3d" && dt > 0) {
      state.cam3.yaw += ROTATE_RATE * dt / 1000;
      moved = true;
    }
    if (moved) markDirty();
    root.requestAnimationFrame(cycleFrame);
  }

  function setCycling(on) {
    state.cycling = on;
    el("play").className = on ? "btn icon playing" : "btn icon";
    el("play").title = on ? "Pause (Space)" : "Play the revisions in a loop (Space)";
    if (on) {
      state.lastTick = 0;
      state.lastFrameStamp = 0;
      state.periodMs.length = 0;
      state.longIntervals = 0;
      root.requestAnimationFrame(cycleFrame);
    } else {
      markDirty();
    }
  }

  function hitTest(x, y) {
    const zoom = cam().zoom;
    for (let i = state.projected.length - 1; i >= 0; i -= 1) {
      const p = state.projected[i];
      const r = (p.r || nodeRadius(p.node, p.kind, zoom)) + 4;
      if (Math.abs(p.x - x) <= r && Math.abs(p.y - y) <= r) return p.node.id;
    }
    if (state.mode === "2d") return boxAt(state.projected, x, y, plane, zoom);
    return null;
  }

  function canvasPoint(event) {
    const rect = canvas.getBoundingClientRect();
    return { x: event.clientX - rect.left, y: event.clientY - rect.top };
  }

  /* The free area of the canvas between the four docks, in canvas coordinates; the frame and the fit use it. */
  function safeArea() {
    const rect = canvas.getBoundingClientRect();
    const edge = (id) => {
      const r = el(id).getBoundingClientRect();
      return { left: r.left - rect.left, top: r.top - rect.top, right: r.left - rect.left + r.width, bottom: r.top - rect.top + r.height };
    };
    const top = edge("dock-top"), left = edge("dock-left"), right = edge("dock-right"), bottom = edge("dock-bottom");
    const x0 = Math.max(0, left.right + DOCK_GAP), y0 = Math.max(0, top.bottom + DOCK_GAP);
    const x1 = Math.min(rect.width, right.left - DOCK_GAP), y1 = Math.min(rect.height, bottom.top - DOCK_GAP);
    return { left: x0, top: y0, width: Math.max(80, x1 - x0), height: Math.max(80, y1 - y0) };
  }

  /* Open or fold one overlay panel; a fold by the user holds against later responsive defaults. */
  function fold(key, open, byUser) {
    const entry = state.panels[key] || (state.panels[key] = { open: true, user: false });
    entry.open = open;
    if (byUser) entry.user = true;
    el("panel-" + key).className = open ? "panel" : "panel folded";
    el("fold-" + key).textContent = open ? "▾" : "▸";
    markDirty();
  }

  /* Fold the help once the user has done what it explains, unless they set it themselves. */
  function foldHelp() {
    if (!(state.panels.help && state.panels.help.user)) fold("help", false, false);
  }

  /* Apply the stage size: the level decides which panels start open, and the details panel keeps within it. */
  function responsive() {
    const rect = canvas.getBoundingClientRect();
    state.level = responsiveLevel(rect.width, rect.height);
    const defaults = defaultPanels(state.level);
    for (const key of PANEL_KEYS) if (!(state.panels[key] && state.panels[key].user)) fold(key, defaults[key], false);
    if (!state.panelUser) state.panelCollapsed = !defaults.details;
    state.panelHeight = Math.max(PANEL_MIN, Math.min(state.panelHeight, Math.round(rect.height * 0.4)));
    applyPanel();
  }

  /* Apply the details panel's collapsed state and height; the canvas keeps its size because the panel overlays it. */
  function applyPanel() {
    el("panel").className = state.panelCollapsed ? "panel collapsed" : "panel";
    el("panel-toggle").textContent = state.panelCollapsed ? "▴" : "▾";
    if (rootStyle) rootStyle.setProperty("--panel-h", state.panelHeight + "px");
    markDirty();
  }

  /* One pointer or finger moving with the button or finger down: rotate in 3D, pan in 2D or with a modifier. */
  function dragTo(p) {
    const dx = p.x - state.drag.x, dy = p.y - state.drag.y;
    if (Math.abs(p.x - state.drag.startX) + Math.abs(p.y - state.drag.startY) > 3) state.drag.moved = true;
    if (state.drag.pan) {
      cam().panX += dx;
      cam().panY += dy;
      beginGesture();
    } else {
      state.cam3.yaw += dx * 0.008;
      state.cam3.pitch = Math.max(-1.5, Math.min(1.5, state.cam3.pitch + dy * 0.008));
    }
    state.drag.x = p.x;
    state.drag.y = p.y;
    markDirty();
  }

  function touchPoints(event) {
    const rect = canvas.getBoundingClientRect();
    return Array.from(event.touches).map((t) => ({ x: t.clientX - rect.left, y: t.clientY - rect.top }));
  }
  Object.assign(scope, { applyPanel, beginGesture, canvasPoint, cycleFrame, dragTo, fitView, fold, foldHelp, goBack,
    goForward, hitTest, responsive, safeArea, select, setCycling, setMode, setRev, settleGesture, toggleExpand,
    touchPoints });
}
