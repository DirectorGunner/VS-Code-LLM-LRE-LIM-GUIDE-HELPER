/* Offscreen smoke test of the overlay panels and the camera: the first render at the top level, the panels and their
   responsive defaults, folding, the details panel toggle and drag, then keyboard zoom, pinch and fit, run against the
   harness stub document. Usage: node test_init_smoke_panels.js graph_data.json */
"use strict";
const path = require("path");
const {
  GraphView, data, check, draws, rects, listeners, elements, doc, runQueued, fire, api, status, last, snapshotHead,
  changeStatus, topLevel, panelClass, finish
} = require(path.join(__dirname, "init_smoke_harness.js"));

check("first render shows the top level only, each package stamped from a three-faced crate sprite", api.scene().shown.length === topLevel && api.state.lastCounts.drawnNodes > 0 && api.state.lastCounts.drawnNodes <= topLevel && draws.image >= api.state.lastCounts.drawnNodes &&
  api.spriteCount() >= 1 && draws.fill >= 3 * api.spriteCount() && draws.clear >= 1, "shown=" + api.scene().shown.length + " drawn=" + api.state.lastCounts.drawnNodes + " stamps=" + draws.image + " sprites=" + api.spriteCount() + " fills=" + draws.fill);
check("status sits in the bottom panel and reports counts", status().includes("nodes") && status().includes("links"), status().slice(0, 100));
check("relationship, language and kind chips built", doc.getElementById("relation-filters").children.length === GraphView.RELATIONS.length && doc.getElementById("lang-filters").children.length === Object.keys(data.stats.langs).length && doc.getElementById("kind-filters").children.length === Object.keys(GraphView.KIND_STYLE).length);
check("kind chips carry a drawn icon and language chips their colour", doc.getElementById("kind-filters").children.every((c) => c.children[1].className === "icon" && c.children[1].width === 28) && doc.getElementById("lang-filters").children.every((c) => c.children[1].className === "swatch" && c.children[1].style.background));
check("marks list built", doc.getElementById("marks").children.length === 7);
check("most connected list filled at the top level", doc.getElementById("top-connected").children.length > 0, String(doc.getElementById("top-connected").children.length));
check("brand line names the project, the head commit and the state of the working tree", doc.getElementById("brand-sub").textContent.includes(data.project.name) && (data.snapshot.head === null || doc.getElementById("brand-sub").textContent.includes("head " + snapshotHead)) && doc.getElementById("brand-sub").textContent.includes(changeStatus), doc.getElementById("brand-sub").textContent);
check("the details body starts with the snapshot summary", doc.getElementById("panel-body").children.some((c) => c.className === "snapshot" && c.textContent.includes("Snapshot: head " + snapshotHead) && c.textContent.includes("Extractor: component ") && c.textContent.includes("Revision " + last + " ") && c.textContent.includes("Language python: ")));
check("revision readout names the frame and dates it on its own line", doc.getElementById("rev-count").textContent === last + "/" + last + " · working tree" && /^\d{4}-\d{2}-\d{2}:\d{2}:\d{2}$/.test(doc.getElementById("rev-date").textContent), doc.getElementById("rev-count").textContent + " | " + doc.getElementById("rev-date").textContent);
check("no frame ticks or brackets drawn", draws.text <= topLevel + 1, "texts=" + draws.text);
const safe = api.safeArea();
check("free area sits between the four docks", safe.left >= 240 && safe.top >= 90 && safe.left + safe.width <= 1110 && safe.top + safe.height <= 550, JSON.stringify(safe));
check("no zoom control exists", !elements.has("zoom-slider") && !elements.has("zoom-in") && !elements.has("zoom-out") && !elements.has("rev-slider"));
check("wide stage opens every panel", api.state.level === "wide" && GraphView.PANEL_KEYS.every((k) => panelClass(k) === "panel"));
const langTotal = Object.keys(data.stats.langs).length;
check("panel notes read the on counts", doc.getElementById("count-kinds").textContent === Object.keys(GraphView.KIND_STYLE).length + "/" + Object.keys(GraphView.KIND_STYLE).length && doc.getElementById("count-langs").textContent === langTotal + "/" + langTotal &&
  doc.getElementById("count-rels").textContent === GraphView.RELATIONS.length + "/" + GraphView.RELATIONS.length, doc.getElementById("count-kinds").textContent + " " + doc.getElementById("count-langs").textContent + " " + doc.getElementById("count-rels").textContent);
fire("fold-kinds:click", { stopPropagation() {} });
check("fold button folds the node types panel", panelClass("kinds") === "panel folded" && doc.getElementById("fold-kinds").textContent === "▸");
fire("head-kinds:click");
check("header click opens it again", panelClass("kinds") === "panel" && doc.getElementById("fold-kinds").textContent === "▾");
rects.view = { left: 0, top: 0, width: 700, height: 500 };
fire("window:resize");
runQueued(4);
check("narrow stage keeps only the transport open and the user's own fold", api.state.level === "narrow" && panelClass("time") === "panel" && panelClass("langs") === "panel folded" && panelClass("help") === "panel folded" && panelClass("view") === "panel folded" && panelClass("kinds") === "panel", api.state.level);
check("narrow stage collapses the details panel to its status line", doc.getElementById("panel").className === "panel collapsed");
rects.view = { left: 0, top: 0, width: 1280, height: 760 };
fire("window:resize");
runQueued(6);
check("wide stage opens the panels again", api.state.level === "wide" && panelClass("langs") === "panel" && panelClass("help") === "panel" && doc.getElementById("panel").className === "panel");
check("panel starts open at its default height", doc.getElementById("panel").className === "panel" && api.state.panelHeight === 200);
fire("panel-toggle:click");
check("panel collapses to the status line", doc.getElementById("panel").className === "panel collapsed" && doc.getElementById("panel-toggle").textContent === "▴");
fire("panel-toggle:click");
check("panel expands again", doc.getElementById("panel").className === "panel");
fire("panel-handle:mousedown", { clientY: 500, preventDefault() {} });
listeners.get("window:mousemove")({ clientX: 0, clientY: 440 });
listeners.get("window:mouseup")({ clientX: 0, clientY: 440, button: 0 });
check("dragging the handle resizes the panel", api.state.panelHeight === 260 && api.state.panelDrag === null, String(api.state.panelHeight));

const key = listeners.get("document:keydown");
const zoomBefore = api.state.cam3.zoom;
key({ key: "+", target: { tagName: "CANVAS" } });
check("plus key zooms in", api.state.cam3.zoom > zoomBefore);
key({ key: "-", target: { tagName: "CANVAS" } });
check("minus key zooms back out", Math.abs(api.state.cam3.zoom - zoomBefore) < 1e-9);
const touchStart = listeners.get("view:touchstart"), touchMove = listeners.get("view:touchmove"), touchEnd = listeners.get("view:touchend");
check("touch handlers registered", Boolean(touchStart && touchMove && touchEnd));
touchStart({ touches: [{ clientX: 500, clientY: 300 }, { clientX: 700, clientY: 300 }], preventDefault() {} });
touchMove({ touches: [{ clientX: 450, clientY: 300 }, { clientX: 750, clientY: 300 }], preventDefault() {} });
touchEnd({ touches: [] });
check("pinch zooms by the finger spread", Math.abs(api.state.cam3.zoom - zoomBefore * 1.5) < 1e-9, api.state.cam3.zoom.toFixed(4));
fire("fit-view:click");
runQueued(3020);
check("fit view sets a finite camera", Number.isFinite(api.state.cam3.zoom) && Number.isFinite(api.state.cam3.panX) && api.state.cam3.zoom > 0, "zoom=" + api.state.cam3.zoom.toFixed(3));
const fitted = api.state.projected;
const inside = fitted.filter((p) => p.x >= safe.left && p.x <= safe.left + safe.width && p.y >= safe.top && p.y <= safe.top + safe.height).length;
check("fit keeps the shown nodes inside the free area", fitted.length > 0 && inside === fitted.length, inside + " of " + fitted.length);
finish();
