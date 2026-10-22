"use strict";
/* The status line and readouts, the frame clock and timing, the frame itself, the tooltip and the most-connected
   list. Runs once per view over scope, which carries the install names plus doc and data, reading the names earlier
   files placed there at the top and placing its own shared names there at the end; a name a later file declares is
   read from scope where it is used. */
function viewReadout(scope) {
  const { KIND_STYLE, LONG_INTERVAL_MS, RELATIONS, TIMING_FRAMES, TOP_COUNT, aliveAt, asFilter, blitLayer, cam,
    cameraKey, canvas, ctx, data, doc, drawOverlay, drawStatic, el, formatStamp, frameKey, index, kindAtRev,
    labelAtRev, langCount, layer, median, revLabel, revName, scene, sceneCache, state, topConnected } = scope;
  /* Why the scene holds nothing, for the status line. */
  function emptySceneReason() {
    if (state.kinds.size === 0) return "every node type is hidden";
    if (state.filter && state.query !== null && state.query.error === null) return "no node's text as of " + revName(state.rev) + " matches the filter, at any level";
    if (state.selected !== null && index.byId.has(state.selected) && !aliveAt(index.byId.get(state.selected), state.rev)) return "the selected node is not present at " + revName(state.rev);
    if (state.langs.size === 0) return "every language is hidden";
    return "no node is alive at " + revName(state.rev);
  }

  /* The brand line names the snapshot: the project and its worktree, the revisions, the head commit, whether the working
     tree was modified when the graph was built, and the build time. */
  function brandLine() {
    const s = data.snapshot;
    const head = s && s.head ? " · head " + s.head.slice(0, 12) : "";
    const tree = s ? (s.dirty == null ? " · Git change status unavailable" :
      s.dirty ? " · working tree modified, " + s.status_rows + " status rows" : " · clean working tree") : "";
    const project = data.project.name + (data.project.worktree === "linked" ? " (linked worktree)" : "");
    return project + " · " + data.revisions.length + " revisions" + head + tree + " · built " + data.built;
  }

  /* The status line, the panel notes, the revision readout and the history buttons of a frame. The frame timing is
     labelled for what it is: script time is JavaScript only and excludes rasterization and compositing, and the
     callback interval while playing is the time between animation frame callbacks, not a count of dropped frames. */
  function readout(sc, counts) {
    el("count-kinds").textContent = state.kinds.size + "/" + Object.keys(KIND_STYLE).length;
    el("count-langs").textContent = state.langs.size + "/" + langCount;
    el("count-rels").textContent = state.types.size + "/" + RELATIONS.length;
    let status = counts.nodes + " nodes · " + counts.edges + " links · " + revLabel();
    if (sc.baseline) status += " · baseline revision, changes show from revision 2";
    if (sc.changes) status += " · changes at this revision: added " + counts.addedNodes + " nodes and " + counts.addedEdges + " links, removed " + counts.removedNodes + " nodes and " + counts.removedEdges + " links";
    if (state.selected !== null) status += asFilter(state.query) !== null ? " · selection, its links lit, every match kept in view" : " · selection";
    if (state.filter && state.query !== null && state.query.error !== null) status += " · regex /" + state.filter + "/ does not compile (" + state.query.error + "), nothing hidden";
    else if (state.filter && state.regex) status += " · regex /" + state.filter + "/ keeps only the nodes whose text it matches, at every level";
    else if (state.filter) status += " · filter \"" + state.filter + "\" keeps only the nodes carrying every word, at every level" + (/[*?]/.test(state.filter) ? ", * any run of characters and ? one character" : "");
    if (counts.nodes === 0) status += " · nothing shown: " + emptySceneReason();
    if (state.lastBundles > 0) status += " · flat links drawn as " + state.lastBundles + " bundles between files, hover or select a node for its own links";
    if (state.selected !== null || state.filter) status += ", Reset or Esc shows everything";
    if (state.hovered !== null) status += " · " + state.hovered;
    if (state.measure) status += " · measuring step " + (state.measure.at + 1) + " of " + state.measure.steps.length;
    if (state.frameMs.length) {
      status += " · script " + state.frameMs[state.frameMs.length - 1].toFixed(1) + " ms last frame, median " + median(state.frameMs).toFixed(1) + " over the last " + state.frameMs.length + " retained frames of at most " + TIMING_FRAMES + " (JavaScript only, excludes rasterization and compositing)";
      if (state.cycling && state.periodMs.length) status += " · callback interval median " + median(state.periodMs).toFixed(1) + " ms over the last " + state.periodMs.length + " retained intervals of at most " + TIMING_FRAMES + " while playing, " + state.longIntervals + " long intervals over " + LONG_INTERVAL_MS + " ms since play started (not a count of dropped frames)";
    }
    status += " · drew " + counts.drawnNodes + " nodes and " + counts.drawnLinks + " links";
    el("status").textContent = status;
    const current = data.revisions[state.rev - 1];
    el("rev-count").textContent = state.rev + "/" + data.revisions.length + " · " + current.label;
    el("rev-date").textContent = formatStamp(current.time);
    el("depth-value").textContent = String(state.depth);
    const back = el("nav-back"), forward = el("nav-forward");
    back.disabled = state.history.back.length === 0;
    forward.disabled = state.history.forward.length === 0;
    back.title = "Back through the selections and revisions (Alt+Left): " + state.history.back.length + " behind";
    forward.title = "Forward again (Alt+Right): " + state.history.forward.length + " ahead";
  }

  let panelKey = null;
  /* A millisecond clock for the frame readout: the host's performance clock, or the date clock without one. */
  const now = () => (typeof performance !== "undefined" && performance.now ? performance.now() : Date.now());

  /* Keeps the last TIMING_FRAMES values of a timing list. */
  function pushTiming(list, value) {
    list.push(value);
    if (list.length > TIMING_FRAMES) list.shift();
  }

  /* One frame, timed: the script time from the start of the frame to its end feeds the readout of the next frame. */
  function render() {
    const start = now();
    renderFrame();
    pushTiming(state.frameMs, now() - start);
  }

  /* A frame: the static layer redraws only when its key changed, or, during a flat-view gesture, is copied moved and
     scaled to the new camera; then it is copied to the stage and the overlay draws over it. The details panel and
     the most-connected list rebuild only when the scene or the panel's own state changed. */
  function renderFrame() {
    const camera = cam();
    const rect = canvas.getBoundingClientRect();
    const sc = scene();
    const frameId = frameKey(rect);
    const key = frameId + "|" + cameraKey(camera);
    if (layer.key !== key) {
      if (state.gesture && state.mode === "2d" && layer.frame === frameId) {
        blitLayer(camera, rect);
        readout(sc, layer.counts);
        return;
      }
      drawStatic(sc, camera, rect, frameId, key);
    }
    ctx.globalAlpha = 1;
    ctx.clearRect(0, 0, rect.width, rect.height);
    ctx.drawImage(layer.canvas, 0, 0, rect.width, rect.height);
    drawOverlay(camera, rect);
    readout(sc, layer.counts);
    const wanted = sceneCache.key + "|" + state.panelVersion;
    if (panelKey !== wanted) {
      scope.renderPanel(layer.allEdges, sc.nb);
      renderTop(sc.edges);
      panelKey = wanted;
    }
    renderTooltip();
  }

  function renderTooltip() {
    const tip = el("tooltip");
    const p = state.hovered !== null && !state.drag ? state.projected.find((q) => q.node.id === state.hovered) : undefined;
    if (!p) {
      tip.className = "";
      return;
    }
    const node = p.node;
    const d = state.degrees.get(node.id) || { out: 0, in: 0 };
    tip.textContent = "";
    const name = doc.createElement("div");
    name.className = "name";
    name.textContent = p.label;
    const meta = doc.createElement("div");
    meta.className = "dim";
    meta.textContent = p.kind + (node.lang ? " · " + node.lang : "") + " · out " + d.out + " · in " + d.in + (state.expanded.has(node.id) ? " · open" : ((index.children.get(node.id) || []).length ? " · double-click to open" : ""));
    const id = doc.createElement("div");
    id.textContent = node.id;
    tip.appendChild(name);
    tip.appendChild(meta);
    tip.appendChild(id);
    tip.style.left = (p.x + 14) + "px";
    tip.style.top = (p.y + 14) + "px";
    tip.className = "show";
  }

  function renderTop(edges) {
    const list = el("top-connected");
    list.textContent = "";
    for (const row of topConnected(edges, TOP_COUNT)) {
      const node = index.byId.get(row.id);
      const li = doc.createElement("li");
      const button = doc.createElement("button");
      button.type = "button";
      button.textContent = labelAtRev(node) + " [" + kindAtRev(node) + "] " + row.total;
      button.title = row.out + " out, " + row.in + " in: " + node.id;
      button.addEventListener("click", () => scope.select(node.id, true));
      li.appendChild(button);
      list.appendChild(li);
    }
  }
  Object.assign(scope, { brandLine, now, pushTiming, render });
}
