/* Loads the component's view files in the order a JSON file names into this node context and installs GraphView on a
   root whose prototype is the global object, so the node checks reach the declared functions and stub the browser
   names on the exported root. The order file is the check script's second argument: {"dir": <view directory>,
   "files": [<file name in run order>, ...]}, written by the test from the page's declared order. */
"use strict";
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const orderPath = process.argv[3];
if (!orderPath) {
  console.error("usage: node <check script> <graph_data.json> <view_order.json>");
  process.exit(2);
}
const order = JSON.parse(fs.readFileSync(orderPath, "utf8"));
const script = order.files.map((name) => fs.readFileSync(path.join(order.dir, name), "utf8")).join("\n");
vm.runInThisContext(script, { filename: "graph_view.js" });
const root = Object.create(globalThis);
globalThis.graphViewInstall(root);
module.exports = root;
