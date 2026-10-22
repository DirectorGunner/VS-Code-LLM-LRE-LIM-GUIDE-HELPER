/* Node checks for the prototype's pure functions over the built data. Usage: node test_graph_view.js graph_data.json */
"use strict";
const fs = require("fs");
const path = require("path");
const { GraphView } = require(path.join(__dirname, "graph_view.js"));

const file = process.argv[2];
if (!file) {
  console.error("usage: node test_graph_view.js <graph_data.json>");
  process.exit(2);
}
const data = JSON.parse(fs.readFileSync(file, "utf8"));
let failures = 0;
const check = (name, ok, detail) => {
  console.log((ok ? "OK   " : "FAIL ") + name + (detail === undefined ? "" : " " + detail));
  if (!ok) failures += 1;
};

const index = GraphView.buildIndex(data);
const last = data.revisions.length;
const relationTypes = new Set(GraphView.RELATIONS.map((r) => r.type));
const kinds = new Set(Object.keys(GraphView.KIND_STYLE));
const langs = new Set(Object.keys(data.stats.langs));
const all = new Set(relationTypes);

check("revisions", data.revisions.length >= 2, String(data.revisions.length));
check("nodes", data.nodes.length > 1000, String(data.nodes.length));
check("edges", data.edges.length > 1000, String(data.edges.length));
check("languages beyond python", langs.size >= 3, Array.from(langs).sort().join(" "));
check("unique node ids", index.byId.size === data.nodes.length);
check("every parent exists", data.nodes.every((n) => n.parent === null || index.byId.has(n.parent)));
check("every edge endpoint exists", data.edges.every((e) => index.byId.has(e.s) && index.byId.has(e.t)));
check("every edge type is a relationship", data.edges.every((e) => relationTypes.has(e.type)), Object.keys(data.stats.types).join(" "));
check("call counts match the stored edges", data.stats.types.calls === data.edges.length && data.edges.length > 0);
const edgeSet = new Set(data.edges);
check("every edge carries its evidence source, its status and at least one site with a line, a rule, a status and its text", data.edges.every((e) => e.ev === "static" && ["resolved", "candidate"].includes(e.st) && Array.isArray(e.sites) && e.sites.length > 0 && e.sites.every((s) => Number.isInteger(s.l) && typeof s.x === "string" && typeof s.k === "string" && typeof s.st === "string" && Array.isArray(s.i))), JSON.stringify(data.stats.evidence));
check("each call has the declared evidence source", data.edges.every((e) => e.type === "calls" && GraphView.RELATIONS.find((r) => r.type === e.type).ev === e.ev));
check("candidate sites retain their status and test-associated calls are flagged", data.edges.filter((e) => e.st === "candidate").every((e) => e.sites.some((s) => s.st === "candidate")) && data.edges.some((e) => e.ft === true && e.type === "calls"));
check("every node has a source kind", data.nodes.every((n) => ["package", "file", "class", "function", "section"].includes(n.kind)));
check("every unresolved site names a reason the data explains, with its lines and its candidates, each candidate being a source node", data.nodes.every((n) => !n.un || n.un.every((row) => row.length === 7 && typeof data.reasons[row[2]] === "string" &&
  Array.isArray(row[3]) && row[3].length <= 40 && row[6] >= row[3].length && row[5].every((c) => index.byId.has(c)))) && data.nodes.some((n) => n.un && n.un.some((row) => row[5].length > 0 && row[5].every((c) => index.byId.has(c)))));
check("an edge's status is the status its sites give it at the newest revision it is alive in, and statusAt answers an earlier revision from the sites alive there",
  data.edges.every((e) => { const end = e.intervals[e.intervals.length - 1][1]; return GraphView.statusAt(e, end === null ? last : end - 1) === e.st; }) &&
  GraphView.statusAt({ sites: [{ i: [[1, 2]], st: "candidate" }, { i: [[2, null]], st: "resolved" }] }, 1) === "candidate" &&
  GraphView.statusAt({ sites: [{ i: [[1, 2]], st: "candidate" }, { i: [[2, null]], st: "resolved" }] }, 2) === "resolved");
const historyUnavailable = data.snapshot.history.capability && !data.snapshot.history.capability.available;
const headKnown = typeof data.snapshot.head === "string" && /^[0-9a-f]{40}$/.test(data.snapshot.head);
check("the snapshot names its source identity and reports known or unavailable Git facts", (headKnown || (historyUnavailable && data.snapshot.head === null)) &&
  (typeof data.snapshot.dirty === "boolean" || (historyUnavailable && data.snapshot.dirty === null)) &&
  /^[0-9a-f]{64}$/.test(data.snapshot.input_sha256) && /^[0-9a-f]{64}$/.test(data.snapshot.extractor.component_sha256) &&
  typeof data.snapshot.extractor.python === "string" && Object.keys(data.snapshot.languages).length >= 5, data.snapshot.head || "Git head unavailable");
check("every revision carries its identity, counts, skipped and failed inputs and call coverage", data.revisions.every((r) =>
  (r.kind === "commit" ? /^[0-9a-f]{40}$/.test(r.sha) && /^[0-9a-f]{40}$/.test(r.tree) :
    r.kind === "worktree" && (typeof r.dirty === "boolean" || (historyUnavailable && r.dirty === null))) &&
  /^[0-9a-f]{64}$/.test(r.input_sha256) && r.files >= r.parsed &&
  Array.isArray(r.skipped_rows) && r.skipped_rows.length === r.skipped && Array.isArray(r.failure_rows) && r.failure_rows.length === r.failures &&
  r.calls.python.sites === r.calls.python.resolved + r.calls.python.candidate + r.calls.python.unresolved), data.revisions.map((r) => r.label + " " + r.parsed + "/" + r.files).join(", "));
check("the current-folder frame follows the retained commits", data.revisions[last - 1].kind === "worktree" && data.revisions[last - 1].head === data.snapshot.head &&
  data.revisions.slice(0, -1).every((r) => r.kind === "commit") &&
  (data.snapshot.history.refreshed === false || data.revisions[last - 2].sha === data.snapshot.head));
check("symbols carry their file language", data.nodes.every((n) => n.kind === "package" ? n.lang === null : typeof n.lang === "string"));
check("every language has a colour", Object.keys(data.stats.langs).every((lang) => typeof GraphView.LANG_COLOR[lang] === "string"));
check("two-dimensional positions and boxes present", data.nodes.every((n) => typeof n.x2 === "number" && typeof n.y2 === "number" && n.w2 > 0 && n.h2 > 0));
const byParent = new Map();
for (const n of data.nodes) { const list = byParent.get(n.parent) || []; list.push(n); byParent.set(n.parent, list); }
let overlaps = 0, outside = 0, biggest = 0;
const boxById = new Map(GraphView.planeBoxes(data.nodes).map((b) => [b.id, b]));
for (const [parent, kids] of byParent) {
  overlaps += GraphView.overlappingBoxes(kids.map((k) => boxById.get(k.id)), 5).length;
  biggest = Math.max(biggest, kids.length);
  if (parent !== null) for (const k of kids) if (!GraphView.boxInside(boxById.get(k.id), boxById.get(parent))) outside += 1;
}
check("no sibling boxes overlap in the flat plane", overlaps === 0, overlaps + " overlapping pairs; largest sibling set " + biggest);
check("every child box lies inside its parent box", outside === 0, outside + " outside");
const planeWidth = Math.max(...data.nodes.map((n) => n.x2 + n.w2 / 2)) - Math.min(...data.nodes.map((n) => n.x2 - n.w2 / 2));
const planeHeight = Math.max(...data.nodes.map((n) => n.y2 + n.h2 / 2)) - Math.min(...data.nodes.map((n) => n.y2 - n.h2 / 2));
const sphere = 2 * Math.max(...data.nodes.map((n) => Math.hypot(n.x, n.y, n.z)));
check("the flat plane is far wider and taller than the three-dimensional sphere", planeWidth > 4 * sphere && planeHeight > 4 * sphere, "plane " + planeWidth.toFixed(0) + "x" + planeHeight.toFixed(0) + " sphere " + sphere.toFixed(0));
check("overlap detector sees an overlap", GraphView.overlappingBoxes([{ id: "a", left: 0, right: 10, top: 10, bottom: 0 }, { id: "b", left: 5, right: 15, top: 5, bottom: -5 }, { id: "c", left: 20, right: 30, top: 10, bottom: 0 }], 5).length === 1);
check("plane metrics present", !!data.plane && data.plane.cell > 0 && data.plane.pad > 0 && data.plane.header > 0, JSON.stringify(data.plane));
const containers = data.nodes.filter((n) => GraphView.planeContainer(n, data.plane));
const leaves = data.nodes.filter((n) => !GraphView.planeContainer(n, data.plane));
check("containers are exactly the nodes with children", containers.length === byParent.size - (byParent.has(null) ? 1 : 0) && containers.every((n) => byParent.has(n.id)) && leaves.every((n) => !byParent.has(n.id)), containers.length + " containers " + leaves.length + " leaves");
check("a container anchors in its own header and a leaf at its centre", containers.every((n) => { const a = GraphView.planeAnchor(n, data.plane); const b = boxById.get(n.id); return a.x2 > b.left && a.x2 < b.right && a.y2 < b.top && a.y2 > b.top - (data.plane.pad + data.plane.header); }) && leaves.every((n) => { const a = GraphView.planeAnchor(n, data.plane); return a.x2 === n.x2 && a.y2 === n.y2; }));
const hitPlane = { cell: 14, gap: 4, pad: 10, header: 12 };
const hitPoints = [{ x: 100, y: 100, node: { id: "outer", w2: 400, h2: 300 } }, { x: 120, y: 130, node: { id: "inner", w2: 100, h2: 80 } }, { x: 300, y: 250, node: { id: "leaf", w2: 14, h2: 14 } }];
check("box hit picks the smallest container under the point", GraphView.boxAt(hitPoints, 150, 150, hitPlane, 1) === "inner" && GraphView.boxAt(hitPoints, 400, 300, hitPlane, 1) === "outer" && GraphView.boxAt(hitPoints, 900, 900, hitPlane, 1) === null);
check("layout level follows the stage width and height", GraphView.responsiveLevel(1400, 800) === "wide" && GraphView.responsiveLevel(1000, 600) === "medium" && GraphView.responsiveLevel(900, 860) === "medium" && GraphView.responsiveLevel(1400, 500) === "narrow" && GraphView.responsiveLevel(700, 900) === "narrow");
const wideDefaults = GraphView.defaultPanels("wide"), mediumDefaults = GraphView.defaultPanels("medium"), narrowDefaults = GraphView.defaultPanels("narrow");
check("panel defaults open everything wide, a first-look set medium, the transport only narrow", GraphView.PANEL_KEYS.every((k) => wideDefaults[k]) && wideDefaults.details && !mediumDefaults.help && mediumDefaults.kinds && mediumDefaults.view && mediumDefaults.level && mediumDefaults.find && !mediumDefaults.marks && !mediumDefaults.langs && !mediumDefaults.rels && GraphView.PANEL_KEYS.every((k) => narrowDefaults[k] === (k === "time")) && !narrowDefaults.details);
check("nine overlay panels: four top, three left, two right", GraphView.PANEL_KEYS.length === 9 && GraphView.PANEL_KEYS.slice(0, 4).join() === "time,kinds,langs,rels" && GraphView.PANEL_KEYS.slice(4, 7).join() === "find,marks,help" && GraphView.PANEL_KEYS.slice(7).join() === "view,level");
check("intervals well formed", data.nodes.concat(data.edges).every((r) => r.intervals.length > 0 && r.intervals.every((iv) => iv[0] >= 1 && (iv[1] === null || iv[1] > iv[0]))));

let endpointsAlive = true;
for (const e of data.edges) {
  for (let rev = 1; rev <= last; rev += 1) {
    if (GraphView.aliveAt(e, rev) && !(GraphView.aliveAt(index.byId.get(e.s), rev) && GraphView.aliveAt(index.byId.get(e.t), rev))) endpointsAlive = false;
  }
}
check("edge alive implies endpoints alive at every revision", endpointsAlive);

const alivePerRev = [];
for (let rev = 1; rev <= last; rev += 1) alivePerRev.push(data.nodes.filter((n) => GraphView.aliveAt(n, rev)).length);
check("nodes alive per revision", alivePerRev.every((c) => c > 0), alivePerRev.join(" "));

const packages = new Set(data.nodes.filter((n) => n.kind === "package").map((n) => n.id));
const shown = GraphView.shownNodes(data, index, packages, kinds, langs, last);
check("packages expanded shows files without symbols", shown.every((n) => n.kind === "package" || n.kind === "file") && shown.some((n) => n.kind === "file"), String(shown.length) + " shown");
const shownIds = new Set(shown.map((n) => n.id));
const rolled = GraphView.rollupEdges(data, index, packages, kinds, langs, last, all, false);
check("rolled-up edges join shown nodes only", rolled.every((e) => shownIds.has(e.s) && shownIds.has(e.t)), String(rolled.length) + " links");
check("every rolled-up link keeps its raw links, as many as it counts, each an edge of the data of its type", rolled.every((e) => Array.isArray(e.raw) && e.raw.length === e.count && e.raw.every((r) => edgeSet.has(r) && r.type === e.type)) && rolled.some((e) => e.raw.length > 1));
check("a link from a node to itself never rolls up into the scene", rolled.every((e) => e.s !== e.t) && data.edges.some((e) => e.s === e.t && e.type === "calls"));
const counted = rolled.reduce((sum, e) => sum + e.count, 0);
const aliveTyped = data.edges.filter((e) => GraphView.aliveAt(e, last));
check("rollup keeps every alive edge once, minus those inside one shown node", counted <= aliveTyped.length && counted > 0, counted + " of " + aliveTyped.length);
const structure = GraphView.structureEdges(shown, index);
check("structure lines join shown parents to shown children", structure.length > 0 && structure.every((e) => shownIds.has(e.s) && shownIds.has(e.t)), String(structure.length));

const noPython = new Set(Array.from(langs).filter((l) => l !== "python"));
const withoutPython = GraphView.shownNodes(data, index, packages, kinds, noPython, last);
check("hiding python removes python files and keeps others", withoutPython.every((n) => n.lang !== "python") && withoutPython.some((n) => n.kind === "file"), String(withoutPython.length) + " shown");
const rolledNoPython = GraphView.rollupEdges(data, index, packages, kinds, noPython, last, all, false);
check("hidden language drops its edges instead of rolling them up", rolledNoPython.every((e) => index.byId.get(e.s).lang !== "python" && index.byId.get(e.t).lang !== "python"));

const none = new Set();
const top = GraphView.shownNodes(data, index, none, kinds, langs, last);
check("nothing expanded shows only top-level nodes", top.every((n) => n.parent === null) && top.length > 0, String(top.length));
const topEdges = GraphView.rollupEdges(data, index, none, kinds, langs, last, all, false);
check("top level still has links between packages", topEdges.length > 0 && topEdges.every((e) => e.count >= 1), String(topEdges.length));

const vanished = GraphView.vanishedNodes(data, index, packages, kinds, langs, last);
check("vanished nodes were alive at the previous revision and not at this one", vanished.length > 0 && vanished.every((n) => GraphView.aliveAt(n, last - 1) && !GraphView.aliveAt(n, last)), String(vanished.length));
check("no node vanishes at the first revision", GraphView.vanishedNodes(data, index, packages, kinds, langs, 1).length === 0);
const goneEdges = GraphView.rollupEdges(data, index, packages, kinds, langs, last, all, true);
const drawn = new Set(shown.concat(vanished).map((n) => n.id));
check("removed links are flagged and join drawn nodes", goneEdges.length > 0 && goneEdges.every((e) => e.gone && drawn.has(e.s) && drawn.has(e.t)), String(goneEdges.length));
check("alive links are not flagged as removed", rolled.every((e) => !e.gone));

const degrees = GraphView.degrees(rolled);
const summed = Array.from(degrees.values()).reduce((sum, d) => sum + d.out, 0);
check("degrees count every rolled-up edge once on its source", summed === counted, summed + " of " + counted);
check("degree totals equal out plus in", Array.from(degrees.values()).every((d) => d.total === d.out + d.in));
const most = GraphView.topConnected(rolled, 8);
check("most connected list is sorted and bounded", most.length === 8 && most.every((row, i) => i === 0 || most[i - 1].total >= row.total), most.slice(0, 3).map((r) => r.id + "=" + r.total).join(" "));

const exactLabel = shown.find((n) => n.kind === "file").label;
const hits = GraphView.searchNodes(data, exactLabel, last, 10);
check("search puts the exact label first", hits.length > 0 && hits[0].label === exactLabel, exactLabel);
check("search is bounded and alive", hits.length <= 10 && hits.every((n) => GraphView.aliveAt(n, last)));
check("search of nothing returns nothing", GraphView.searchNodes(data, "   ", last, 10).length === 0);
const prefixHits = GraphView.searchNodes(data, exactLabel.slice(0, 3), last, 10);
check("prefix matches rank before substring matches", prefixHits.every((n, i) => i === 0 || !(prefixHits[i - 1].label.toLowerCase().includes(exactLabel.slice(0, 3).toLowerCase()) && !prefixHits[i - 1].label.toLowerCase().startsWith(exactLabel.slice(0, 3).toLowerCase()) && n.label.toLowerCase().startsWith(exactLabel.slice(0, 3).toLowerCase()))));

const term = "reprose";
const filtered = GraphView.shownNodes(data, index, none, kinds, langs, last, term);
check("a filter term keeps only the nodes whose text carries it, at every level", filtered.length > 0 && filtered.every((n) => index.texts.get(n.id).includes(term)) && filtered.some((n) => n.kind === "function") && filtered.some((n) => n.kind === "file"), String(filtered.length));
check("a filter ignores the expansion", GraphView.shownNodes(data, index, packages, kinds, langs, last, term).length === filtered.length);
const docOnly = data.nodes.find((n) => GraphView.aliveAt(n, last) && n.doc && n.doc.toLowerCase().includes(term) && !n.id.toLowerCase().includes(term) && !n.label.toLowerCase().includes(term));
check("a docstring or section body alone admits its node", docOnly !== undefined && filtered.some((n) => n.id === docOnly.id), docOnly ? docOnly.id : "no such node");
const ownWord = (n) => n.names.split(" ").find((w) => w.length > 3 && !(n.id + n.label + (n.doc || "")).toLowerCase().includes(w.toLowerCase()));
const named = data.nodes.find((n) => GraphView.aliveAt(n, last) && n.kind === "function" && n.names && ownWord(n));
const word = named ? ownWord(named).toLowerCase() : "";
check("an identifier name alone admits its function", named !== undefined && GraphView.shownNodes(data, index, none, kinds, langs, last, word).some((n) => n.id === named.id), named ? named.id + " by " + word : "no such function");
const filteredEdges = GraphView.rollupEdges(data, index, none, kinds, langs, last, all, false, term);
const filteredIds = new Set(filtered.map((n) => n.id));
check("filtered links join shown nodes only", filteredEdges.length > 0 && filteredEdges.every((e) => filteredIds.has(e.s) && filteredIds.has(e.t)), String(filteredEdges.length));
check("the ranked list and the filter agree on the match set", GraphView.searchNodes(data, term, last, data.nodes.length, index.texts).length === filtered.length);
const earlyTexts = index.textsAt(1);
check("the text index is kept per revision and the latest revision is the default", index.textsAt(last) === index.texts && earlyTexts !== index.texts && earlyTexts.size === index.texts.size && data.nodes.some((n) => n.text && earlyTexts.get(n.id) !== index.texts.get(n.id)));
const varied = data.nodes.find((n) => n.text && n.text.length > 1);
check("a node's text at a revision is the variant alive then, and its latest text otherwise", varied !== undefined && (varied.text.includes(GraphView.textAt(varied, 1)) || GraphView.textAt(varied, 1) === varied) && GraphView.textAt(varied, last).label === varied.label && GraphView.textAt({ id: "x", label: "y" }, 1).label === "y", varied ? varied.id + " " + varied.text.length + " variants" : "no varied node");
check("the ranked list and the filter agree at the first revision on its own text", GraphView.searchNodes(data, term, 1, data.nodes.length, earlyTexts).length === GraphView.shownNodes(data, index, none, kinds, langs, 1, term).length);
const words = GraphView.filterWords("  Reprose   CAMPAIGN ");
check("a query splits into lower-cased words", words.length === 2 && words[0] === "reprose" && words[1] === "campaign", words.join("|"));
const twoWords = GraphView.shownNodes(data, index, none, kinds, langs, last, "reprose campaign");
check("every word of a query must occur, anywhere in the text and in any order", twoWords.length > 0 && twoWords.length < filtered.length && twoWords.every((n) => GraphView.textMatches(index.texts.get(n.id), words)) && GraphView.shownNodes(data, index, none, kinds, langs, last, "campaign reprose").length === twoWords.length, twoWords.length + " of " + filtered.length);
check("the ranked list and the filter agree on a two-word query", GraphView.searchNodes(data, "reprose campaign", last, data.nodes.length, index.texts).length === twoWords.length);
const wild = GraphView.compileFilter("reprose*runner", false);
check("a wildcard word compiles with * as any run of characters", wild !== null && !wild.regex && wild.error === null && wild.words.length === 1 && wild.test("x reprose campaign\nrunner y") && !wild.test("runner before reprose"));
check("? stands for one character and every other character for itself", GraphView.compileFilter("expl?rer", false).test("explorer") && !GraphView.compileFilter("expl?rer", false).test("explrer") && GraphView.compileFilter("a.b(c", false).test("a.b(c") && !GraphView.compileFilter("a.b", false).test("axb"));
const wildShown = GraphView.shownNodes(data, index, none, kinds, langs, last, wild);
check("a wildcard word keeps only the nodes whose text fits it, at every level", wildShown.length > 0 && wildShown.length < filtered.length && wildShown.every((n) => /reprose[\s\S]*runner/.test(index.texts.get(n.id))), wildShown.length + " of " + filtered.length);
check("the ranked list and the filter agree on a wildcard query, given compiled or as text", GraphView.searchNodes(data, "reprose*runner", last, data.nodes.length, index.texts).length === wildShown.length && GraphView.shownNodes(data, index, none, kinds, langs, last, "reprose*runner").length === wildShown.length);
const anchored = GraphView.compileFilter("^test_", true);
const anchoredShown = GraphView.shownNodes(data, index, none, kinds, langs, last, anchored);
check("a regular expression matches case aside with ^ fitting a line of the node's text", anchored.regex && anchored.error === null && GraphView.compileFilter("REPROSE", true).test("reprose") && anchoredShown.length > 0 && anchoredShown.every((n) => index.texts.get(n.id).split("\n").some((line) => line.startsWith("test_"))), String(anchoredShown.length));
const either = GraphView.shownNodes(data, index, none, kinds, langs, last, GraphView.compileFilter("campaign|runner", true));
const union = new Set([...GraphView.shownNodes(data, index, none, kinds, langs, last, "campaign"), ...GraphView.shownNodes(data, index, none, kinds, langs, last, "runner")].map((n) => n.id));
check("an alternation keeps the union of its two plain filters", either.length > 0 && either.length === union.size && either.every((n) => union.has(n.id)), either.length + " of " + union.size);
check("the ranked list and the filter agree on a regular expression", GraphView.searchNodes(data, "campaign|runner", last, data.nodes.length, index.texts, true).length === either.length);
const digits = GraphView.compileFilter("color[1-9]", true);
check("color[1-9] matches color followed by one digit from 1 to 9 and nothing else", digits.error === null && digits.test("uses color7") && !digits.test("colors") && !digits.test("color0"));
const broken = GraphView.compileFilter("color[1-9", true);
check("a pattern that does not compile keeps its error and hides nothing", broken !== null && broken.error !== null && broken.test("anything") && GraphView.shownNodes(data, index, none, kinds, langs, last, broken).length === GraphView.shownNodes(data, index, none, kinds, langs, last, "").length && GraphView.searchNodes(data, "color[1-9", last, 10, index.texts, true).length === 0, broken.error);
check("an empty query compiles to nothing in both modes", GraphView.compileFilter("   ", false) === null && GraphView.compileFilter("", true) === null);
check("median takes the middle value, the mean of the two middle values, or zero for none", GraphView.median([5, 1, 3]) === 3 && GraphView.median([4, 1, 3, 2]) === 2.5 && GraphView.median([7]) === 7 && GraphView.median([]) === 0);
const symbolLevel = GraphView.rollupEdges(data, index, new Set([...packages, ...data.nodes.filter((n) => n.kind === "file").map((n) => n.id)]), kinds, langs, last, all, false);
const restLayer = GraphView.flatRestEdges(symbolLevel, index);
const container = (id) => { const n = index.byId.get(id); return n.kind === "file" || n.kind === "package"; };
check("at rest the flat view draws the links between symbols once per pair of files", restLayer.length < symbolLevel.length && restLayer.reduce((sum, e) => sum + e.count, 0) === symbolLevel.reduce((sum, e) => sum + e.count, 0) && restLayer.every((e) => !e.files || (container(e.s) && container(e.t))) && restLayer.some((e) => e.files), restLayer.length + " drawn for " + symbolLevel.length + " links");
const anchorOf = (id) => GraphView.planeAnchor(index.byId.get(id), data.plane);
const ends = (poly, e) => poly[0].x2 === anchorOf(e.s).x2 && poly[0].y2 === anchorOf(e.s).y2 && poly[poly.length - 1].x2 === anchorOf(e.t).x2 && poly[poly.length - 1].y2 === anchorOf(e.t).y2;
const parentKind = (id) => { const p = index.byId.get(id).parent; return p === null ? null : index.byId.get(p).kind; };
const inFile = data.edges.find((e) => index.byId.get(e.s).parent !== null && index.byId.get(e.s).parent === index.byId.get(e.t).parent && parentKind(e.s) === "file");
const inFilePoly = GraphView.bundlePolygon(inFile.s, inFile.t, index, data.plane);
check("a link between two symbols of one file bows through the file and ends at both anchors", inFilePoly.length === 3 && ends(inFilePoly, inFile), inFile.s + " -> " + inFile.t);
const cousins = data.edges.find((e) => { const a = index.byId.get(e.s), b = index.byId.get(e.t); return parentKind(e.s) === "file" && parentKind(e.t) === "file" && a.parent !== b.parent && index.byId.get(a.parent).parent === index.byId.get(b.parent).parent; });
const cousinPoly = GraphView.bundlePolygon(cousins.s, cousins.t, index, data.plane);
check("a link between symbols of two sibling files routes through both files and not their package", cousinPoly.length === 4 && ends(cousinPoly, cousins), cousins.s + " -> " + cousins.t);
const fileCentre = index.byId.get(index.byId.get(cousins.s).parent);
const third = { x2: cousinPoly[0].x2 + (cousinPoly[3].x2 - cousinPoly[0].x2) / 3, y2: cousinPoly[0].y2 + (cousinPoly[3].y2 - cousinPoly[0].y2) / 3 };
check("an inner point sits between its container's centre and the straight line by the bundling strength", Math.abs(cousinPoly[1].x2 - (GraphView.BUNDLE * fileCentre.x2 + (1 - GraphView.BUNDLE) * third.x2)) < 1e-6 && Math.abs(cousinPoly[1].y2 - (GraphView.BUNDLE * fileCentre.y2 + (1 - GraphView.BUNDLE) * third.y2)) < 1e-6, "bundle " + GraphView.BUNDLE);
const topOf = (id) => { let c = id; while (index.byId.get(c).parent !== null) c = index.byId.get(c).parent; return c; };
const crossTop = data.edges.find((e) => topOf(e.s) !== topOf(e.t));
const crossPoly = GraphView.bundlePolygon(crossTop.s, crossTop.t, index, data.plane);
check("a link across top-level packages routes up one chain and down the other, the same on every call", crossPoly.length >= 4 && ends(crossPoly, crossTop) && crossPoly.every((p) => Number.isFinite(p.x2) && Number.isFinite(p.y2)) && JSON.stringify(crossPoly) === JSON.stringify(GraphView.bundlePolygon(crossTop.s, crossTop.t, index, data.plane)), crossPoly.length + " points");
check("the data carries docstrings and identifier names", data.nodes.some((n) => n.kind === "function" && n.doc) && data.nodes.some((n) => n.kind === "class" && n.doc) && data.nodes.some((n) => n.kind === "file" && n.lang === "python" && n.doc) && data.nodes.some((n) => n.kind === "section" && n.doc) && data.nodes.some((n) => n.kind === "function" && n.names));

const candidate = shown.find((n) => n.kind === "file" && rolled.some((e) => e.s === n.id && e.type === "calls"));
if (candidate) {
  const nb = GraphView.neighbourhood(rolled, candidate.id, 2);
  check("neighbourhood starts at the selection", nb.forward.get(candidate.id) === 0 && nb.backward.get(candidate.id) === 0);
  check("neighbourhood respects depth", Array.from(nb.forward.values()).every((d) => d <= 2) && Array.from(nb.backward.values()).every((d) => d <= 2), candidate.id + " forward=" + (nb.forward.size - 1) + " backward=" + (nb.backward.size - 1));
  const direct = rolled.filter((e) => e.s === candidate.id).map((e) => e.t);
  check("direct targets at distance one", direct.every((t) => nb.forward.get(t) === 1));
  const keep = new Set([...nb.forward.keys(), ...nb.backward.keys()]);
  check("selection keeps fewer nodes than shown", keep.size < shown.length && keep.size >= 2, keep.size + " of " + shown.length);
} else {
  check("a file with rolled-up call edges exists", false);
}

const cam = { yaw: 0, pitch: 0, zoom: 2, panX: 0, panY: 0, cx: 100, cy: 100 };
const p = GraphView.project3d({ x: 10, y: 5, z: 7 }, cam);
check("unrotated projection keeps x and y", p.x === 120 && p.y === 90 && p.depth === 7);
const q = GraphView.project3d({ x: 10, y: 0, z: 0 }, Object.assign({}, cam, { yaw: Math.PI / 2 }));
check("quarter turn moves x into depth", Math.abs(q.x - 100) < 1e-9 && Math.abs(q.depth + 10) < 1e-9);
const flat = GraphView.project2d({ x2: 10, y2: 5 }, cam);
check("two-dimensional projection uses the radial positions", flat.x === 120 && flat.y === 90 && flat.depth === 0);
const fit = GraphView.fitCamera([{ x: -100, y: -50 }, { x: 100, y: 50 }], 1000, 600, 50);
check("fit camera scales the span into the canvas with its margin", Math.abs(fit.zoom - 4.5) < 1e-9 && fit.panX === 0 && fit.panY === 0, JSON.stringify(fit));
const offset = GraphView.fitCamera([{ x: 0, y: 0 }, { x: 200, y: 100 }], 1000, 600, 50);
check("fit camera pans the span centre to the canvas centre", Math.abs(offset.panX + 100 * offset.zoom) < 1e-9 && Math.abs(offset.panY + 50 * offset.zoom) < 1e-9, JSON.stringify(offset));
const zc = { zoom: 1, panX: 0, panY: 0, cx: 100, cy: 100 };
GraphView.zoomAt(zc, 150, 100, 2);
check("zoom around a point keeps that point in place", zc.zoom === 2 && zc.panX === -50 && zc.panY === 0, JSON.stringify(zc));
check("revision stamp reads as date, colon, hours and minutes", GraphView.formatStamp("2026-08-01T20:13:52-07:00") === "2026-08-01:20:13" && GraphView.formatStamp("2026-09-24T10:17:19Z") === "2026-09-24:10:17");
check("depth scale runs from the far to the near node", GraphView.depthScale(-100, -100, 100) === 0.6 && Math.abs(GraphView.depthScale(100, -100, 100) - 1.4) < 1e-9);
check("link opacity at rest falls with the count", GraphView.restAlpha(42) === 0.5 && Math.abs(GraphView.restAlpha(4825) - 700 / 4825) < 1e-9 && GraphView.restAlpha(34297) === 0.1);
check("shade lightens above one and darkens below", GraphView.shade("#808080", 1.5) === "rgb(192,192,192)" && GraphView.shade("#808080", 0.5) === "rgb(64,64,64)" && GraphView.shade("#808080", 1) === "rgb(128,128,128)");
const glyphDraws = { fill: 0, stroke: 0, moveTo: 0, lineTo: 0 };
const glyphCtx = new Proxy({}, { get(target, name) { if (typeof name === "string" && name in glyphDraws) return () => { glyphDraws[name] += 1; }; return typeof name === "string" && target[name] === undefined ? () => {} : target[name]; }, set(target, name, value) { target[name] = value; return true; } });
const drawCounts = (fn) => { glyphDraws.fill = 0; glyphDraws.stroke = 0; fn(); return glyphDraws.fill + "f" + glyphDraws.stroke + "s"; };
const symbols = [["crate", null], ["sheet", "#c3a6ff"], ["clock", null], ["gear", null], ["ribbon", null]];
const glyphCounts = {}, iconCounts = {};
for (const [glyph, band] of symbols) {
  glyphCounts[glyph] = drawCounts(() => GraphView.drawGlyph(glyphCtx, glyph, 0, 0, 10, "#808080", band));
  iconCounts[glyph] = drawCounts(() => GraphView.drawIcon(glyphCtx, glyph, 0, 0, 10, "#808080", band));
}
check("crate glyph draws three faces and strokes its straps", glyphCounts.crate === "3f1s", glyphCounts.crate);
check("sheet glyph draws its face and its fold and strokes its lines", glyphCounts.sheet === "2f1s", glyphCounts.sheet);
check("clock glyph draws its case, its dial and two gears and strokes its bezel, ticks and hands", glyphCounts.clock === "4f3s", glyphCounts.clock);
check("gear glyph draws its side, its teeth and its hub and strokes a highlight", glyphCounts.gear === "3f1s", glyphCounts.gear);
check("ribbon glyph draws its shadow and its body", glyphCounts.ribbon === "2f0s", glyphCounts.ribbon);
check("flat icons draw the same shape language without depth", iconCounts.crate === "1f1s" && iconCounts.sheet === "2f1s" && iconCounts.clock === "3f3s" && iconCounts.gear === "2f0s" && iconCounts.ribbon === "1f0s", JSON.stringify(iconCounts));
glyphDraws.moveTo = 0;
glyphDraws.lineTo = 0;
GraphView.gearPath(glyphCtx, 0, 0, 10, 8, 0.74);
check("a gear path has four points per tooth", glyphDraws.moveTo === 1 && glyphDraws.lineTo === 31, glyphDraws.moveTo + " moves " + glyphDraws.lineTo + " lines");
check("every kind carries a flat shape, one symbol and a colour, functions a gear and classes a clock", Object.values(GraphView.KIND_STYLE).every((s) => s.shape && s.glyph && /^#[0-9a-f]{6}$/.test(s.color)) && new Set(Object.values(GraphView.KIND_STYLE).map((s) => s.glyph)).size === 5 && GraphView.KIND_STYLE.function.glyph === "gear" && GraphView.KIND_STYLE.class.glyph === "clock");
const leafNode = { h2: data.plane.cell }, boxNode = { h2: data.plane.cell * 3 };
check("flat icon radius follows the cell or the header and gives way below the minimum", GraphView.flatRadius(leafNode, data.plane, 0.02) === null && GraphView.flatRadius(leafNode, data.plane, 2) === data.plane.cell * 0.42 * 2 && GraphView.flatRadius(boxNode, data.plane, 2) === (data.plane.pad + data.plane.header) * 0.4 * 2 && GraphView.flatRadius(leafNode, data.plane, 2) >= GraphView.ICON_MIN);
const floorFit = GraphView.fitCamera([{ x: 0, y: 0 }, { x: 100000, y: 100000 }], 1000, 600, 50);
const flatFit = GraphView.fitCamera([{ x: 0, y: 0 }, { x: 100000, y: 100000 }], 1000, 600, 50, GraphView.ZOOM_MIN_FLAT);
check("fit camera stops at the view's zoom floor", floorFit.zoom === GraphView.ZOOM_MIN && Math.abs(flatFit.zoom - 0.005) < 1e-12, floorFit.zoom + " " + flatFit.zoom);
const zf = { zoom: 1, panX: 0, panY: 0, cx: 100, cy: 100 };
GraphView.zoomAt(zf, 100, 100, 0.001);
const zoomFloor3d = zf.zoom;
GraphView.zoomAt(zf, 100, 100, 0.001, GraphView.ZOOM_MIN_FLAT);
check("zoom floor is per view and the flat floor lies below", zoomFloor3d === GraphView.ZOOM_MIN && zf.zoom === GraphView.ZOOM_MIN_FLAT && GraphView.ZOOM_MIN_FLAT < GraphView.ZOOM_MIN, zoomFloor3d + " " + zf.zoom);
check("call relationships have forward and reverse names and static evidence", GraphView.RELATIONS.length === 1 && GraphView.RELATIONS[0].type === "calls" && GraphView.RELATIONS[0].ev === "static" && GraphView.RELATIONS[0].out === "calls" && GraphView.RELATIONS[0].in === "called by");
check("node radius grows with package size", GraphView.nodeRadius({ kind: "package", desc: 500 }, "package", 1) > GraphView.nodeRadius({ kind: "package", desc: 1 }, "package", 1));
check("node colour follows language", GraphView.nodeColor({ kind: "file", lang: "python" }, "file") !== GraphView.nodeColor({ kind: "file", lang: "typescript" }, "file"));

/* A synthetic history, independent of the built data, in which a function became a class and a heading was renamed. */
const heldText = (i, label, kind) => ({ i, label, doc: "", names: "", kind });
const history = {
  revisions: [{ rev: 1 }, { rev: 2 }],
  nodes: [
    { id: "m.py", kind: "file", lang: "python", label: "m.py", parent: null, intervals: [[1, null]], desc: 1 },
    { id: "m.py::item", kind: "class", lang: "python", label: "item", parent: "m.py", intervals: [[1, null]], desc: 0, text: [heldText([[1, 2]], "item", "function"), heldText([[2, null]], "item", "class")] },
    { id: "notes.md", kind: "file", lang: "markdown", label: "notes.md", parent: null, intervals: [[1, null]], desc: 2 },
    { id: "notes.md#1", kind: "section", lang: "markdown", label: "Topic overview", parent: "notes.md", intervals: [[1, null]], desc: 0, text: [heldText([[1, 2]], "Topic", "section"), heldText([[2, null]], "Topic overview", "section")] },
    { id: "notes.md#2", kind: "section", lang: "markdown", label: "Topic notes", parent: "notes.md", intervals: [[1, null]], desc: 0 }
  ],
  edges: []
};
const heldIndex = GraphView.buildIndex(history);
const item = heldIndex.byId.get("m.py::item"), topic = heldIndex.byId.get("notes.md#1");
const kindless = { kind: "class", label: "z", text: [{ i: [[1, null]], label: "z" }] };
check("a node's kind and label at a revision are those its text variant held there, else its own, and a variant without a kind keeps the node's", GraphView.kindAt(item, 1) === "function" && GraphView.kindAt(item, 2) === "class" && GraphView.labelAt(topic, 1) === "Topic" && GraphView.labelAt(topic, 2) === "Topic overview" && GraphView.kindAt(heldIndex.byId.get("notes.md#2"), 1) === "section" && GraphView.kindAt(kindless, 1) === "class");
const noClass = new Set(Object.keys(GraphView.KIND_STYLE).filter((kind) => kind !== "class"));
const heldShown = (rev, filter) => GraphView.shownNodes(history, heldIndex, new Set(["m.py", "notes.md"]), noClass, new Set(["python", "markdown"]), rev, filter).map((n) => n.id);
check("the kind filter admits a node by the kind it held at the revision, opened or under a find filter", heldShown(1).includes("m.py::item") && !heldShown(2).includes("m.py::item") && heldShown(1, "item").includes("m.py::item") && !heldShown(2, "item").includes("m.py::item"), heldShown(1).join(" ") + " / " + heldShown(2).join(" "));
const ranked = (query, rev) => GraphView.searchNodes(history, query, rev, 10, null).map((n) => n.id).join(" ");
check("search matches and ranks by the label each node held at the revision", ranked("topic", 1) === "notes.md#1 notes.md#2" && ranked("topic", 2) === "notes.md#2 notes.md#1" && ranked("overview", 1) === "" && ranked("overview", 2) === "notes.md#1", ranked("topic", 1) + " / " + ranked("topic", 2));
check("a symbol's size follows the kind passed for the revision drawn", GraphView.nodeRadius(item, "function", 1) < GraphView.nodeRadius(item, "class", 1));

const stage = { width: 100, height: 50 };
check("a box on the stage or within the margin draws and one beyond it is skipped", GraphView.onStage(10, 10, 20, 20, stage, 0) && GraphView.onStage(-30, 10, -5, 20, stage, 24) && !GraphView.onStage(-30, 10, -25, 20, stage, 24) && !GraphView.onStage(10, 60, 20, 70, stage, 5));
check("a run is judged by its bounding box", GraphView.runOnStage([{ x: -50, y: 25 }, { x: 150, y: 25 }], stage, 0) && !GraphView.runOnStage([{ x: -50, y: -30 }, { x: -20, y: -10 }], stage, 5));
check("a rectangle run closes on its first corner", JSON.stringify(GraphView.rectRun(1, 2, 3, 4)) === JSON.stringify([{ x: 1, y: 2 }, { x: 4, y: 2 }, { x: 4, y: 6 }, { x: 1, y: 6 }, { x: 1, y: 2 }]));
check("link width grows with the count and caps at three", GraphView.linkWidth({ count: 1 }) === 0.8 && GraphView.linkWidth({ count: 4 }) === 2.8 && GraphView.linkWidth({ count: 64 }) === 3);
const pathCounts = { beginPath: 0, stroke: 0, fill: 0, moveTo: 0, lineTo: 0, quadraticCurveTo: 0, arc: 0, rect: 0 };
const pathCtx = new Proxy({}, { get(target, name) { if (typeof name === "string" && name in pathCounts) return () => { pathCounts[name] += 1; }; return typeof name === "string" && target[name] === undefined ? () => {} : target[name]; }, set(target, name, value) { target[name] = value; return true; } });
const resetPaths = () => { for (const k of Object.keys(pathCounts)) pathCounts[k] = 0; };
const batches = new Map();
GraphView.batchAdd(batches, "#22c8ff", 0.3, 1, [{ x: 0, y: 0 }, { x: 10, y: 0 }]);
GraphView.batchAdd(batches, "#22c8ff", 0.304, 1.04, [{ x: 0, y: 5 }, { x: 10, y: 5 }]);
GraphView.batchAdd(batches, "#ff6b81", 0.3, 1, [{ x: 0, y: 0 }, { x: 5, y: 5 }, { x: 10, y: 0 }]);
check("runs of one colour, opacity and width share a batch, opacity rounded to fiftieths and width to tenths", batches.size === 2 && Array.from(batches.values())[0].runs.length === 2, String(batches.size));
resetPaths();
GraphView.batchFlush(pathCtx, batches, true);
check("a flush strokes one path per batch, curves runs of three or more points, and empties the batches", pathCounts.beginPath === 2 && pathCounts.stroke === 2 && pathCounts.moveTo === 3 && pathCounts.lineTo === 2 && pathCounts.quadraticCurveTo === 1 && batches.size === 0, JSON.stringify(pathCounts));
GraphView.batchAdd(batches, "#22c8ff", 0.3, 1, GraphView.rectRun(0, 0, 10, 10));
resetPaths();
GraphView.batchFlush(pathCtx, batches, false);
check("a straight flush draws every segment as a line", pathCounts.moveTo === 1 && pathCounts.lineTo === 4 && pathCounts.quadraticCurveTo === 0 && pathCounts.stroke === 1, JSON.stringify(pathCounts));
const shapes = new Map();
GraphView.shapeBatchAdd(shapes, "dot", "#2ec4b6", 0.5, 1, 1, 2, 2);
GraphView.shapeBatchAdd(shapes, "dot", "#2ec4b6", 0.5, 5, 5, 2, 2);
GraphView.shapeBatchAdd(shapes, "triangle", "#a985ff", 0.5, 5, 5, 2, 2);
GraphView.shapeBatchAdd(shapes, "rect", "#a985ff", 0.14, 0, 0, 20, 10);
resetPaths();
GraphView.shapeBatchFlush(pathCtx, shapes);
check("shapes of one kind and colour fill as one path, dots as arcs, boxes as rects", pathCounts.fill === 3 && pathCounts.arc === 2 && pathCounts.rect === 1 && pathCounts.lineTo === 2 && shapes.size === 0, JSON.stringify(pathCounts));
check("the cull margin, sprite bound, veil and settle delay are set", GraphView.CULL_MARGIN > 0 && GraphView.SPRITE_MAX > GraphView.ICON_MIN && GraphView.VEIL > 0 && GraphView.VEIL < 1 && GraphView.SETTLE_MS > 0);

console.log("checks failed=" + failures);
process.exit(failures ? 1 : 0);
