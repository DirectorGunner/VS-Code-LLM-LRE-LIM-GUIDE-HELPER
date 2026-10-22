"use strict";
/* The measured inspection journey. Runs once per view over scope, which carries the install names plus doc and data,
   reading the names earlier files placed there at the top and placing its own shared names there at the end; a name a
   later file declares is read from scope where it is used. */
function viewMeasure(scope) {
  const { HOME2, HOME3, LONG_INTERVAL_MS, ROTATE_RATE, aliveAt, beginGesture, bumpPanel, cam, canvas, data, files,
    fitView, floorOf, goBack, layer, now, packages, render, root, select, setCycling, setMode, setRev,
    settleGesture, state, zoomAt } = scope;
  /* Inspect an existing call's target, its evidence and caller, another revision and the way back; then measure
     rotation, pan, zoom, the symbol scene and revision playback. Missing call evidence is reported explicitly. */
  function journeySteps(view) {
    const steps = [];
    const step = (name, run) => steps.push({ name, run });
    const linkTo = (type) => (layer.allEdges || []).find((x) => x.t === state.selected && x.type === type) || null;
    const call = () => data.edges.find((e) => e.type === "calls" && e.s !== e.t && aliveAt(e, state.rev)) || null;
    step("mode " + view, () => setMode(view));
    step("home camera at the symbols level, latest revision", () => { Object.assign(state.cam3, HOME3); Object.assign(state.cam2, HOME2); state.expanded = new Set([...packages(), ...files()]); state.rev = data.revisions.length; if (state.selected !== null) select(null, false); });
    step("find a called definition", () => { const e = call(); if (e) select(e.t, true); return e ? undefined : "no non-self call alive at the latest revision"; });
    step("open the caller's evidence", () => { const e = linkTo("calls"); if (e) { state.evidence = { s: e.s, t: e.t, type: e.type }; bumpPanel(); } return e ? undefined : "no call link"; });
    step("select the caller", () => { const e = linkTo("calls"); if (e) select(e.s, true); return e ? undefined : "no call link"; });
    if (data.revisions.length > 1) {
      step("first revision", () => setRev(1));
      step("back to the working tree", () => (goBack() ? undefined : "nothing to go back to"));
    }
    step("back to the called definition", () => (goBack() ? undefined : "nothing to go back to"));
    for (let i = 1; i <= 10; i += 1) step((view === "3d" ? "rotate frame " : "pan frame ") + i, () => { if (state.mode === "3d") state.cam3.yaw += ROTATE_RATE / 60; else state.cam2.panX += 2; });
    step("zoom in", () => { const c = cam(); zoomAt(c, c.cx, c.cy, c.zoom * 1.5, floorOf()); beginGesture(); });
    step("pan", () => { cam().panX += 40; beginGesture(); });
    step("settle", () => { if (state.settle !== null) { root.clearTimeout(state.settle); settleGesture(); } });
    step("symbols level", () => { select(null, false); state.expanded = new Set([...packages(), ...files()]); });
    step("fit the symbol scene", () => fitView());
    for (let r = 1; r <= data.revisions.length; r += 1) step("revision " + r + " at the symbols level", () => { state.rev = r; });
    step("files level at the latest revision", () => { state.expanded = packages(); state.rev = data.revisions.length; });
    return steps;
  }

  /* Starts the measured journey in the current view and then the other, one step per animation frame, while the
     play loop is off. */
  function startMeasure() {
    if (state.measure) return false;
    setCycling(false);
    const other = state.mode === "3d" ? "2d" : "3d";
    state.measure = { steps: journeySteps(state.mode).concat(journeySteps(other)), at: 0, rows: [], lastStamp: 0, started: now() };
    root.requestAnimationFrame(measureFrame);
    return true;
  }

  /* One step of the measured journey: the step runs, the frame renders, and the row records the script time of both,
     which is JavaScript only, the interval since the previous callback, which is not a count of dropped frames, and
     what the frame drew. */
  function measureFrame(timestamp) {
    const m = state.measure;
    if (!m) return;
    const interval = m.lastStamp > 0 ? timestamp - m.lastStamp : null;
    m.lastStamp = timestamp;
    const step = m.steps[m.at];
    const start = now();
    const found = step.run();
    state.dirty = false;
    render();
    const scriptMs = now() - start;
    const counts = layer.counts || {};
    m.rows.push({ step: step.name, view: state.mode, script_ms: Math.round(scriptMs * 100) / 100, callback_interval_ms: interval === null ? null : Math.round(interval * 100) / 100, shown_nodes: counts.nodes, shown_links: counts.edges, drawn_nodes: counts.drawnNodes, drawn_links: counts.drawnLinks, static_redraws: state.lastStatic, blits: state.lastBlit, rev: state.rev, selected: state.selected, note: typeof found === "string" ? found : undefined });
    m.at += 1;
    if (m.at < m.steps.length) {
      root.requestAnimationFrame(measureFrame);
      return;
    }
    finishMeasure();
  }

  function finishMeasure() {
    const m = state.measure;
    state.measure = null;
    const rect = canvas.getBoundingClientRect();
    const s = data.snapshot || {};
    const report = {
      measured: "script_ms is the JavaScript time of the step and its render, excluding rasterization and compositing; callback_interval_ms is the time since the previous animation frame callback, not a count of dropped frames; steps holds every step of this run, none sampled away, and long_intervals counts the steps whose callback interval exceeded " + LONG_INTERVAL_MS + " ms",
      agent: typeof navigator !== "undefined" && navigator.userAgent ? navigator.userAgent : "no navigator",
      stage: { width: rect.width, height: rect.height, devicePixelRatio: root.devicePixelRatio || 1 },
      graph: { nodes: data.nodes.length, edges: data.edges.length, built: data.built, head: s.head || null, dirty: s.dirty === undefined ? null : s.dirty },
      total_ms: Math.round((now() - m.started) * 100) / 100,
      steps: m.rows,
      long_intervals: m.rows.filter((r) => r.callback_interval_ms !== null && r.callback_interval_ms > LONG_INTERVAL_MS).length
    };
    state.measureReport = report;
    if (typeof console !== "undefined" && console.log) console.log("graph measurement " + JSON.stringify(report));
    bumpPanel();
  }
  Object.assign(scope, { measureFrame, startMeasure });
}
