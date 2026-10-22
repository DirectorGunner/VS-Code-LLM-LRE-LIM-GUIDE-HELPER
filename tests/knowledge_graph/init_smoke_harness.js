/* Harness of the offscreen smoke tests: stub document and canvas objects, timers held apart from the animation
   frames, the page init against the graph data named on the command line, and the status helpers the check scripts
   share. Required by test_init_smoke.js and test_init_smoke_panels.js, each run as node <script> graph_data.json */
"use strict";
const fs = require("fs");
const path = require("path");
const mod = require(path.join(__dirname, "graph_view.js"));
const { GraphView } = mod;

const file = process.argv[2];
if (!file) {
  console.error("usage: node " + path.basename(process.argv[1]) + " <graph_data.json>");
  process.exit(2);
}
const data = JSON.parse(fs.readFileSync(file, "utf8"));
let failures = 0;
const check = (name, ok, detail) => {
  console.log((ok ? "OK   " : "FAIL ") + name + (detail === undefined ? "" : " " + detail));
  if (!ok) failures += 1;
};

const draws = { fill: 0, stroke: 0, text: 0, clear: 0, image: 0 };
const ctx = new Proxy({}, {
  get(target, name) {
    if (name === "fill") return () => { draws.fill += 1; };
    if (name === "stroke") return () => { draws.stroke += 1; };
    if (name === "fillText") return () => { draws.text += 1; };
    if (name === "clearRect") return () => { draws.clear += 1; };
    if (name === "drawImage") return () => { draws.image += 1; };
    if (typeof name === "string") return target[name] === undefined ? () => {} : target[name];
    return undefined;
  },
  set(target, name, value) { target[name] = value; return true; }
});
/* Stage and dock rectangles: a wide stage with the docks around a free middle. */
const rects = {
  view: { left: 0, top: 0, width: 1280, height: 760 },
  "dock-top": { left: 10, top: 10, width: 1260, height: 80 },
  "dock-left": { left: 10, top: 98, width: 230, height: 440 },
  "dock-right": { left: 1110, top: 98, width: 160, height: 440 },
  "dock-bottom": { left: 10, top: 550, width: 1260, height: 200 }
};
const listeners = new Map();
function element(id) {
  const node = {
    id, text: "", value: "", max: "", checked: false, type: "", className: "", title: "", style: {}, tagName: "DIV",
    children: [],
    get textContent() { return node.text; },
    set textContent(value) { node.text = String(value); node.children.length = 0; },
    appendChild(child) { node.children.push(child); return child; },
    addEventListener(type, fn) { listeners.set(id + ":" + type, fn); },
    classList: { add() {}, remove() {} },
    getBoundingClientRect() { return rects[id] || rects.view; },
    getContext() { return ctx; }
  };
  return node;
}
const elements = new Map();
let created = 0;
const doc = {
  getElementById(id) { if (!elements.has(id)) elements.set(id, element(id)); return elements.get(id); },
  createElement(tag) { created += 1; return element("created-" + tag + "-" + created); },
  createTextNode(text) { return { text }; },
  addEventListener(type, fn) { listeners.set("document:" + type, fn); }
};
const queued = [];
mod.requestAnimationFrame = (fn) => { queued.push(fn); return queued.length; };
mod.addEventListener = (type, fn) => { listeners.set("window:" + type, fn); };
mod.devicePixelRatio = 1;
/* Timers run apart from the animation frames, so a gesture's settle can be held back while its frames run. */
const timers = new Map();
let timerId = 0;
mod.setTimeout = (fn) => { timerId += 1; timers.set(timerId, fn); return timerId; };
mod.clearTimeout = (id) => { timers.delete(id); };
const runTimers = () => { const batch = Array.from(timers.values()); timers.clear(); for (const fn of batch) fn(); return batch.length; };
const runQueued = (timestamp) => { const batch = queued.splice(0); for (const fn of batch) fn(timestamp); return batch.length; };
const fire = (key, event) => listeners.get(key)(event || {});

let api = null;
try {
  api = GraphView.init(doc, data);
  runQueued(0);
  check("init and first render run", true);
} catch (error) {
  check("init and first render run", false, String(error && error.stack || error));
  process.exit(1);
}
const status = () => doc.getElementById("status").textContent;
const last = data.revisions.length;
const snapshotHead = (data.snapshot.head || "unavailable").slice(0, 12);
const changeStatus = data.snapshot.dirty == null ? "Git change status unavailable" :
  data.snapshot.dirty ? "working tree modified, " + data.snapshot.status_rows + " status rows" : "clean working tree";
const topAt = (rev) => data.nodes.filter((n) => n.parent === null && GraphView.aliveAt(n, rev)).length;
const topLevel = topAt(last);
const panelClass = (key) => doc.getElementById("panel-" + key).className;
const camSnapshot = () => JSON.stringify([api.state.cam3, api.state.cam2]);
const finish = () => {
  console.log("smoke failed=" + failures);
  process.exit(failures ? 1 : 0);
};
module.exports = {
  GraphView, data, check, draws, rects, listeners, elements, doc, queued, runTimers, runQueued, fire, api, status,
  last, snapshotHead, changeStatus, topAt, topLevel, panelClass, camSnapshot, finish
};
