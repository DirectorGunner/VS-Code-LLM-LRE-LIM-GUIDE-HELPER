"use strict";
/* The pointer, touch, wheel, button, chip, find and keyboard listeners and the first layout. Runs once per view over
   scope, which carries the install names plus doc and data, reading the names earlier files placed there at the top
   and placing its own shared names there at the end; a name a later file declares is read from scope where it is
   used. */
function viewListeners(scope) {
  const { HOME2, HOME3, KIND_STYLE, LANG_COLOR, PANEL_KEYS, PANEL_MIN, RELATIONS, applyPanel, beginGesture, brandLine,
    buildMarks, cam, canvas, canvasPoint, chips, data, doc, dragTo, drawIcon, el, files, fitView, floorOf, fold,
    foldHelp, goBack, goForward, hitTest, index, markDirty, packages, renderSearch, resize, responsive, root,
    searchNodes, select, setCycling, setMode, setRev, startMeasure, state, toggleExpand, touchPoints, zoomAt } = scope;
  canvas.addEventListener("mousedown", (event) => {
    const p = canvasPoint(event);
    state.drag = { x: p.x, y: p.y, startX: p.x, startY: p.y, pan: event.shiftKey || event.button !== 0 || state.mode === "2d", moved: false };
    canvas.classList.add("dragging");
    event.preventDefault();
  });
  root.addEventListener("mousemove", (event) => {
    if (state.panelDrag) {
      const limit = Math.max(PANEL_MIN, Math.round((root.innerHeight || 800) * 0.6));
      state.panelHeight = Math.max(PANEL_MIN, Math.min(limit, Math.round(state.panelDrag.height + state.panelDrag.y - event.clientY)));
      applyPanel();
      return;
    }
    const p = canvasPoint(event);
    state.pointer = event.target === canvas ? p : null;
    if (state.drag) {
      dragTo(p);
    } else {
      /* Hover reads the node under the pointer only while the pointer is on the canvas itself; over a panel, folded or
         open, the nodes behind it stay untouched and any hover clears. */
      const hovered = event.target === canvas ? hitTest(p.x, p.y) : null;
      if (hovered !== state.hovered) {
        state.hovered = hovered;
        markDirty();
      }
    }
  });
  root.addEventListener("mouseup", (event) => {
    if (state.panelDrag) {
      state.panelDrag = null;
      return;
    }
    if (!state.drag) return;
    const p = canvasPoint(event);
    const moved = state.drag.moved;
    state.drag = null;
    canvas.classList.remove("dragging");
    if (!moved && event.button === 0) {
      const hit = hitTest(p.x, p.y);
      if (hit !== null || state.selected === null) select(hit, false);
    }
  });
  canvas.addEventListener("dblclick", (event) => {
    const p = canvasPoint(event);
    const id = hitTest(p.x, p.y);
    if (id !== null) {
      toggleExpand(id);
      foldHelp();
    }
  });
  canvas.addEventListener("touchstart", (event) => {
    const pts = touchPoints(event);
    if (pts.length === 1) {
      state.pinch = null;
      state.drag = { x: pts[0].x, y: pts[0].y, startX: pts[0].x, startY: pts[0].y, pan: state.mode === "2d", moved: false };
    } else if (pts.length >= 2) {
      state.drag = null;
      state.pinch = { dist: Math.hypot(pts[0].x - pts[1].x, pts[0].y - pts[1].y), x: (pts[0].x + pts[1].x) / 2, y: (pts[0].y + pts[1].y) / 2 };
    }
    event.preventDefault();
  }, { passive: false });
  canvas.addEventListener("touchmove", (event) => {
    const pts = touchPoints(event);
    if (state.pinch && pts.length >= 2) {
      const dist = Math.max(1, Math.hypot(pts[0].x - pts[1].x, pts[0].y - pts[1].y));
      const x = (pts[0].x + pts[1].x) / 2, y = (pts[0].y + pts[1].y) / 2;
      const camera = cam();
      zoomAt(camera, x, y, camera.zoom * dist / state.pinch.dist, floorOf());
      camera.panX += x - state.pinch.x;
      camera.panY += y - state.pinch.y;
      state.pinch = { dist, x, y };
      beginGesture();
      markDirty();
    } else if (state.drag && pts.length === 1) {
      dragTo(pts[0]);
    }
    event.preventDefault();
  }, { passive: false });
  canvas.addEventListener("touchend", (event) => {
    if (event.touches.length) return;
    if (state.drag && !state.drag.moved) {
      const hit = hitTest(state.drag.x, state.drag.y);
      if (hit !== null || state.selected === null) select(hit, false);
    }
    state.drag = null;
    state.pinch = null;
  });
  canvas.addEventListener("contextmenu", (event) => event.preventDefault());
  canvas.addEventListener("wheel", (event) => {
    const p = canvasPoint(event);
    const camera = cam();
    zoomAt(camera, p.x, p.y, camera.zoom * Math.exp(-event.deltaY * 0.0015), floorOf());
    beginGesture();
    markDirty();
    event.preventDefault();
  }, { passive: false });

  el("mode-3d").addEventListener("click", () => setMode("3d"));
  el("mode-2d").addEventListener("click", () => setMode("2d"));
  el("rev-back").addEventListener("click", () => setRev(state.rev - 1));
  el("rev-forward").addEventListener("click", () => setRev(state.rev + 1));
  el("play").addEventListener("click", () => setCycling(!state.cycling));
  el("rotate").addEventListener("change", (event) => { state.rotate = event.target.checked; });
  el("changes").addEventListener("change", (event) => { state.changes = event.target.checked; markDirty(); });
  for (const key of PANEL_KEYS) {
    el("fold-" + key).addEventListener("click", (event) => {
      fold(key, !state.panels[key].open, true);
      if (event && event.stopPropagation) event.stopPropagation();
    });
    el("head-" + key).addEventListener("click", () => fold(key, !state.panels[key].open, true));
  }
  /* A filter chip carries its own mark: the kind's icon drawn on a small canvas, the language's colour or the link
     type's line. */
  const chip = (container, registry, key, label, mark, count, set) => {
    const wrapper = doc.createElement("label");
    wrapper.className = "chip";
    const box = doc.createElement("input");
    box.type = "checkbox";
    box.checked = true;
    box.addEventListener("change", () => { if (box.checked) set.add(key); else set.delete(key); markDirty(); });
    let swatch;
    if (mark.icon) {
      swatch = doc.createElement("canvas");
      swatch.className = "icon";
      swatch.width = 28;
      swatch.height = 28;
      const c = typeof swatch.getContext === "function" ? swatch.getContext("2d") : null;
      if (c) {
        c.setTransform(2, 0, 0, 2, 0, 0);
        drawIcon(c, mark.icon, 7, 7, 6, mark.color, null);
      }
    } else {
      swatch = doc.createElement("span");
      swatch.className = mark.cls;
      swatch.style.background = mark.color;
    }
    const counter = doc.createElement("span");
    counter.className = "count";
    counter.textContent = String(count);
    wrapper.appendChild(box);
    wrapper.appendChild(swatch);
    wrapper.appendChild(doc.createTextNode(" " + label + " "));
    wrapper.appendChild(counter);
    container.appendChild(wrapper);
    registry.push({ box, key });
  };
  const setAll = (registry, set, on) => {
    for (const entry of registry) {
      entry.box.checked = on;
      if (on) set.add(entry.key); else set.delete(entry.key);
    }
    markDirty();
  };
  for (const relation of RELATIONS) chip(el("relation-filters"), chips.types, relation.type, relation.out, { cls: "line", color: relation.color }, data.stats.types[relation.type] || 0, state.types);
  for (const lang of Object.keys(data.stats.langs).sort()) chip(el("lang-filters"), chips.langs, lang, lang, { cls: "swatch", color: LANG_COLOR[lang] || "#9aa3ae" }, data.stats.langs[lang], state.langs);
  for (const kind of Object.keys(KIND_STYLE)) chip(el("kind-filters"), chips.kinds, kind, kind, { icon: KIND_STYLE[kind].glyph, color: KIND_STYLE[kind].color }, data.stats.kinds[kind] || 0, state.kinds);
  el("rel-all").addEventListener("click", () => setAll(chips.types, state.types, true));
  el("rel-none").addEventListener("click", () => setAll(chips.types, state.types, false));
  el("lang-all").addEventListener("click", () => setAll(chips.langs, state.langs, true));
  el("lang-none").addEventListener("click", () => setAll(chips.langs, state.langs, false));
  el("kind-all").addEventListener("click", () => setAll(chips.kinds, state.kinds, true));
  el("kind-none").addEventListener("click", () => setAll(chips.kinds, state.kinds, false));
  el("structure").addEventListener("change", (event) => { state.structure = event.target.checked; markDirty(); });
  /* Enter or Find selects and centres the first ranked match; a filtered view stays as it is. */
  function find() {
    const hits = searchNodes(data, el("search").value, state.rev, 1, index.textsAt(state.rev), el("regex").checked);
    el("search-results").className = "";
    if (hits.length) select(hits[0].id, true);
  }
  /* The filter clears with the box: Escape in the box, Escape on the page and Reset empty it and show everything;
     the Regex box keeps its setting. */
  function clearFilter() {
    el("search").value = "";
    el("search-results").className = "";
    if (state.filter) {
      state.filter = "";
      state.query = null;
      markDirty();
    }
  }
  el("search").addEventListener("input", renderSearch);
  el("regex").addEventListener("change", renderSearch);
  el("search").addEventListener("keydown", (event) => {
    if (event.key === "Enter") find();
    else if (event.key === "Escape") clearFilter();
  });
  el("search-go").addEventListener("click", find);
  el("depth").addEventListener("input", (event) => { state.depth = Number(event.target.value); markDirty(); });
  /* The level buttons change what is expanded and nothing else: the camera keeps its place and orientation, and only
     Reset, Fit, Home, the wheel, a pinch, a drag and a selection from a list move it. A double-click on any of the
     five drops the selection without moving the camera. */
  const levelButton = (id, apply) => {
    el(id).addEventListener("click", () => { apply(); markDirty(); });
    el(id).addEventListener("dblclick", () => select(null, false));
  };
  levelButton("collapse-all", () => { state.expanded.clear(); });
  levelButton("default-level", () => { state.expanded = packages(); foldHelp(); });
  levelButton("symbols-level", () => { state.expanded = new Set([...packages(), ...files()]); foldHelp(); });
  levelButton("expand", () => { if (state.selected !== null && !state.expanded.has(state.selected)) toggleExpand(state.selected); });
  levelButton("collapse", () => { if (state.selected !== null && state.expanded.has(state.selected)) toggleExpand(state.selected); });
  el("reset").addEventListener("click", () => { clearFilter(); select(null, false); fitView(); });
  el("labels").addEventListener("change", (event) => { state.labels = event.target.checked; markDirty(); });
  el("reset-view").addEventListener("click", () => {
    Object.assign(state.cam3, HOME3);
    Object.assign(state.cam2, HOME2);
    markDirty();
  });
  el("fit-view").addEventListener("click", fitView);
  el("panel-toggle").addEventListener("click", () => { state.panelCollapsed = !state.panelCollapsed; state.panelUser = true; applyPanel(); });
  el("panel-handle").addEventListener("mousedown", (event) => {
    state.panelDrag = { y: event.clientY, height: state.panelHeight };
    event.preventDefault();
  });
  doc.addEventListener("keydown", (event) => {
    if (event.target && event.target.tagName === "INPUT") return;
    if (event.altKey && event.key === "ArrowLeft") { goBack(); if (event.preventDefault) event.preventDefault(); }
    else if (event.altKey && event.key === "ArrowRight") { goForward(); if (event.preventDefault) event.preventDefault(); }
    else if (event.key === "ArrowLeft") setRev(state.rev - 1);
    else if (event.key === "ArrowRight") setRev(state.rev + 1);
    else if (event.key === "Escape") { clearFilter(); select(null, false); }
    else if (event.key === "e" && state.selected !== null) { if (!state.expanded.has(state.selected)) toggleExpand(state.selected); }
    else if (event.key === "c" && state.selected !== null) { if (state.expanded.has(state.selected)) toggleExpand(state.selected); }
    else if (event.key === "f") fitView();
    else if (event.key === "+" || event.key === "=") { const c = cam(); zoomAt(c, c.cx, c.cy, c.zoom * 1.25, floorOf()); markDirty(); }
    else if (event.key === "-") { const c = cam(); zoomAt(c, c.cx, c.cy, c.zoom / 1.25, floorOf()); markDirty(); }
    else if (event.key === " ") { setCycling(!state.cycling); event.preventDefault(); }
  });
  root.addEventListener("resize", () => { resize(); responsive(); });
  el("nav-back").addEventListener("click", goBack);
  el("nav-forward").addEventListener("click", goForward);
  el("measure").addEventListener("click", startMeasure);
  el("brand-sub").textContent = brandLine();
  buildMarks();
  resize();
  responsive();
  Object.assign(scope, { find });
}
