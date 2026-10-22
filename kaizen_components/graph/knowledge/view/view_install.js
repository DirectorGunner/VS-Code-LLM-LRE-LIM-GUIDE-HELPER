"use strict";
/* Installs GraphView on the root, the global object the view files declared their functions on: the install names
   built once by the four graph files, an init that runs the eight view files over one document and its data and
   answers the view's API, and the pure functions and constants exported beside init. */
function graphViewInstall(root) {
  const env = { root };
  root.graphConstants(env);
  root.graphScene(env);
  root.graphPlane(env);
  root.graphGlyphs(env);
  function init(doc, data) {
    const scope = Object.assign({}, env, { doc, data });
    root.viewState(scope);
    root.viewDraw(scope);
    root.viewReadout(scope);
    root.viewPanel(scope);
    root.viewSearch(scope);
    root.viewControl(scope);
    root.viewMeasure(scope);
    root.viewListeners(scope);
    const { applyPanel, cycleFrame, find, fitView, fold, goBack, goForward, index, layer, measureFrame, render,
      responsive, safeArea, scene, select, setCycling, setMode, setRev, sprites, startMeasure, state, toggleExpand } = scope;
    return {
      state, select, toggleExpand, setRev, setMode, setCycling, fold, responsive, applyPanel, safeArea, render,
        cycleFrame, scene, fitView, find, goBack, goForward, measure: startMeasure, measureFrame, index,
        invalidate: () => { layer.key = null; }, spriteCount: () => sprites.size
    };
  }
  const { aliveAt, addedAt, removedAt, statusAt, buildIndex, textAt, kindAt, labelAt, filterWords, wordTest,
    compileFilter, textMatches, representative, shownNodes, vanishedNodes, rollupEdges, structureEdges, neighbourhood,
    degrees, topConnected, searchNodes, fitCamera, zoomAt, planeBoxes, overlappingBoxes, boxInside, planeContainer,
    planeAnchor, boxRect, boxAt, bundlePolygon, flatRestEdges, responsiveLevel, defaultPanels, formatStamp, median,
    depthScale, restAlpha, shade, gearPath, drawIcon, drawGlyph, flatRadius, project3d, project2d, nodeRadius,
    nodeColor, onStage, runOnStage, rectRun, linkWidth, batchAdd, tracePath, batchFlush, shapeBatchAdd,
    shapeBatchFlush, RELATIONS, LANG_COLOR, KIND_STYLE, PANEL_KEYS, EVIDENCE_TEXT, STATUS_TEXT, ZOOM_MIN,
    ZOOM_MIN_FLAT, ICON_MIN, BUNDLE, CULL_MARGIN, SPRITE_MAX, VEIL, SETTLE_MS, ROTATE_RATE, DT_MAX, LONG_INTERVAL_MS,
    LIST_STEP, HISTORY_LIMIT } = env;
  root.GraphView = { init, aliveAt, addedAt, removedAt, statusAt, buildIndex, textAt, kindAt, labelAt, filterWords,
    wordTest, compileFilter, textMatches, representative, shownNodes, vanishedNodes, rollupEdges, structureEdges,
    neighbourhood, degrees, topConnected, searchNodes, fitCamera, zoomAt, planeBoxes, overlappingBoxes, boxInside,
    planeContainer, planeAnchor, boxRect, boxAt, bundlePolygon, flatRestEdges, responsiveLevel, defaultPanels,
    formatStamp, median, depthScale, restAlpha, shade, gearPath, drawIcon, drawGlyph, flatRadius, project3d,
    project2d, nodeRadius, nodeColor, onStage, runOnStage, rectRun, linkWidth, batchAdd, tracePath, batchFlush,
    shapeBatchAdd, shapeBatchFlush, RELATIONS, LANG_COLOR, KIND_STYLE, PANEL_KEYS, EVIDENCE_TEXT, STATUS_TEXT,
    ZOOM_MIN, ZOOM_MIN_FLAT, ICON_MIN, BUNDLE, CULL_MARGIN, SPRITE_MAX, VEIL, SETTLE_MS, ROTATE_RATE, DT_MAX,
    LONG_INTERVAL_MS, LIST_STEP, HISTORY_LIMIT };
}
graphViewInstall(globalThis);
