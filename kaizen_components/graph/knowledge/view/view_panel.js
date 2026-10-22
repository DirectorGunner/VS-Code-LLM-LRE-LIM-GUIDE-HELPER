"use strict";
/* The details panel with its snapshot summary, relationship groups, expandable lists, unresolved sites, evidence
   block and measurement report. Runs once per view over scope, which carries the install names plus doc and data,
   reading the names earlier files placed there at the top and placing its own shared names there at the end; a name a
   later file declares is read from scope where it is used. */
function viewPanel(scope) {
  const { DOC_LIMIT, EVIDENCE_TEXT, KIND_STYLE, LIST_STEP, RELATIONS, RELATION_BY_TYPE, STATUS_TEXT, aliveAt,
    bumpPanel, chainDown, data, doc, el, formatStamp, heldRev, index, kindAtRev, labelAtRev, langCount, revName, state,
    statusAt, textAtRev } = scope;
  /* The revisions a row of the data is alive at, in words. */
  function spanText(intervals) {
    return intervals.map((iv) => "from " + data.revisions[iv[0] - 1].label + (iv[1] === null ? " to now" : " until " + data.revisions[iv[1] - 1].label)).join("; ");
  }

  const labelOf = (id) => (index.byId.has(id) ? labelAtRev(index.byId.get(id)) : id);
  const reasonText = (reason) => (data.reasons && data.reasons[reason]) || reason;
  const TRUNCATION_TEXT = { ancestor_depth: "ancestry beyond the depth bound was not read", candidate_limit: "candidates beyond the candidate bound are not listed" };

  /* Whether the node's TypeScript file was read by line patterns at the current revision. */
  const patterned = (node) => Boolean(node.m) && aliveAt({ intervals: node.m }, state.rev);

  /* How a node's file was read, for its identity line: the language's extraction method, or the note that a
     TypeScript file fell back to line patterns because the compiler did not compile it. */
  function methodNote(node) {
    if (patterned(node)) return " · TypeScript declaration file or file the compiler did not compile at this revision, read by line patterns: no calls or bindings";
    const table = data.snapshot && data.snapshot.languages;
    if (kindAtRev(node) === "file" && table && table[node.lang]) return " · extraction " + table[node.lang].method;
    return "";
  }

  /* A button that selects a node. */
  function selectButton(id, text) {
    const button = doc.createElement("button");
    button.type = "button";
    button.textContent = text;
    button.title = id;
    button.addEventListener("click", () => scope.select(id, true));
    return button;
  }

  /* A small action button in the panel. */
  function actionButton(text, title, action) {
    const button = doc.createElement("button");
    button.type = "button";
    button.className = "more";
    button.textContent = text;
    button.title = title;
    button.addEventListener("click", action);
    return button;
  }

  /* An expandable list: the first LIST_STEP items and a button for the next LIST_STEP, keyed so a list keeps its
     length while the panel rebuilds; the button carries the remaining count and the total. */
  function listInto(ul, key, items, renderItem) {
    const limit = state.lists.get(key) || LIST_STEP;
    items.slice(0, limit).forEach((item, i) => ul.appendChild(renderItem(item, i)));
    if (items.length > limit) {
      const li = doc.createElement("li");
      const step = Math.min(LIST_STEP, items.length - limit);
      li.appendChild(actionButton("show " + step + " more (" + (items.length - limit) + " remaining of " + items.length + ")", "show the next " + step + " of this list", () => {
        state.lists.set(key, limit + LIST_STEP);
        bumpPanel();
      }));
      ul.appendChild(li);
    }
  }

  /* The raw edges alive at the current revision that run from a node to itself: recursion, which the scene never
     draws and the panel lists. */
  function selfLoops(node) {
    return (index.outEdges.get(node.id) || []).filter((e) => e.t === node.id && state.types.has(e.type) && aliveAt(e, state.rev));
  }

  /* The sites of a raw edge alive at the current revision: what the panel counts and lists, as a read at that
     revision would. */
  function sitesAt(edge) {
    return edge.sites.filter((site) => aliveAt({ intervals: site.i }, state.rev));
  }

  /* The raw edges behind a chosen link: the rolled-up edge's own when the link is in the scene, else every raw edge
     between the two ids of that type, which serves a self-loop. */
  function evidenceRaw(edges, ev) {
    const rolled = edges.find((e) => e.s === ev.s && e.t === ev.t && e.type === ev.type);
    if (rolled && rolled.raw) return rolled.raw;
    return (index.outEdges.get(ev.s) || []).filter((e) => e.t === ev.t && e.type === ev.type);
  }

  /* A revision's files by how the extractor read them: each method group by language, then the files of no known
     language, the most frequent extensions first, and the skipped subjects by their reason. */
  function coverageText(c) {
    const groups = [["semantic", "semantic"], ["pattern", "patterns"], ["file_only", "file node only"]];
    const parts = groups.filter(([key]) => Object.keys(c[key]).length).map(([key, name]) => name + " " + Object.entries(c[key]).map(([lang, n]) => lang + " " + n).join(", "));
    const unsupported = Object.entries(c.unsupported).sort((a, b) => b[1] - a[1] || (a[0] < b[0] ? -1 : 1));
    const total = unsupported.reduce((sum, entry) => sum + entry[1], 0);
    const shown = unsupported.slice(0, 6).map(([ext, n]) => ext + " " + n).join(", ") + (unsupported.length > 6 ? ", " + (unsupported.length - 6) + " more extensions" : "");
    parts.push("no support " + total + " files" + (unsupported.length ? " (" + shown + ")" : ""));
    const skipped = Object.entries(c.skipped);
    parts.push(skipped.reduce((sum, entry) => sum + entry[1], 0) + " skipped" + (skipped.length ? " (" + skipped.map(([reason, n]) => reason + " " + n).join(", ") + ")" : ""));
    return parts.join(" · ");
  }

  /* The snapshot the graph was built from, for the panel when nothing is selected: the project and its checkout, the
     head and the state of the working tree, the extractor versions with the TypeScript gap, every revision's counts
     with its language coverage, TypeScript configurations, skipped inputs and parse failures, the language methods with
     what each finds and misses, what a freshness check covers, and the builder's notes. */
  function snapshotText() {
    const s = data.snapshot;
    if (!s) return "No snapshot identity in this data.";
    const lines = [];
    const p = data.project;
    lines.push("Project: " + p.name + " · " + p.root + " · " + p.worktree + " worktree · checkout " + p.checkout_id + " · project " + p.project_id);
    const changeStatus = s.dirty == null ? ", Git change status unavailable" : s.dirty ?
      ", working tree modified: " + s.status_rows + " status rows, status hash " + s.status_sha256.slice(0, 12) : ", clean working tree";
    lines.push("Snapshot: head " + (s.head || "unavailable").slice(0, 12) + changeStatus + " · input hash " + s.input_sha256.slice(0, 12) + " · built " + s.built + (s.head_time ? " · head committed " + s.head_time : ""));
    if (s.history && s.history.capability && !s.history.capability.available) {
      lines.push("Git history unavailable: " + s.history.capability.reason + "; " + s.history.capability.detail);
      if (s.history.retained) lines.push("Previously stored commit frames retained; not refreshed or verified against Git.");
    }
    lines.push("Extractor: component " + s.extractor.component_sha256.slice(0, 12) + " · python " + s.extractor.python + " · typescript " + (s.extractor.typescript || "not run") + " · node " + (s.extractor.node || "not run") + (s.extractor.typescript_gap ? " · TypeScript read by line patterns: " + s.extractor.typescript_gap : ""));
    for (const r of data.revisions) {
      const calls = Object.entries(r.calls || {}).map(([lang, c]) => lang + " calls " + c.sites + " sites: " + c.resolved + " resolved, " + c.candidate + " candidate, " + c.unresolved + " unresolved").join("; ");
      const tree = r.kind === "commit" ? " " + formatStamp(r.time) : r.dirty == null ? " (Git change status unavailable)" :
        r.dirty ? " (modified tree, " + r.status_rows + " status rows)" : " (clean tree)";
      lines.push("Revision " + r.rev + " " + r.label + tree + ": " + r.files + " files, " + r.parsed + " parsed, " + r.skipped + " skipped, " + r.failures + " parse failures" + (r.typescript ? ", TypeScript " + r.typescript.compiled + " compiled and " + r.typescript.regex + " by line patterns" : "") + (calls ? " · " + calls : ""));
      if (r.coverage) lines.push("  coverage: " + coverageText(r.coverage));
      for (const c of (r.typescript && r.typescript.configurations) || []) lines.push("  TypeScript configuration " + c.config + ": " + c.status + (c.files === null ? "" : ", " + c.files + " files") + (c.failures ? ", " + c.failures + " failures" : "") + (c.reason && c.reason !== s.extractor.typescript_gap ? " · " + c.reason : ""));
      for (const row of (r.skipped_rows || []).slice(0, 20)) lines.push("  skipped " + row.path + ": " + row.reason);
      for (const row of (r.failure_rows || []).slice(0, 20)) lines.push("  failed " + row.path + ": " + row.error);
    }
    for (const [lang, m] of Object.entries(s.languages || {})) lines.push("Language " + lang + ": " + m.method + " · finds " + m.finds + " · misses " + m.misses);
    lines.push("Freshness: select, search and return compare the folder manifest and analyzed input hashes with this build independently of Git.");
    for (const note of s.notes || []) lines.push(note);
    return lines.join("\n");
  }

  /* Why a selected node shows no relationship, naming the filters, the folded or hidden ends, the unresolved sites,
     the extraction method and the revision before calling an absence established. */
  function emptyExplanation(node) {
    const reasons = [];
    if (!aliveAt(node, state.rev)) reasons.push("it is not present at " + revName(state.rev));
    const hiddenTypes = RELATIONS.length - state.types.size, hiddenLangs = langCount - state.langs.size, hiddenKinds = Object.keys(KIND_STYLE).length - state.kinds.size;
    if (hiddenTypes) reasons.push(hiddenTypes + " relationship types are hidden");
    if (hiddenLangs) reasons.push(hiddenLangs + " languages are hidden");
    if (hiddenKinds) reasons.push(hiddenKinds + " node types are hidden");
    const raw = (index.outEdges.get(node.id) || []).concat(index.inEdges.get(node.id) || []).filter((e) => aliveAt(e, state.rev));
    if (raw.length) reasons.push(raw.length + " extracted relationships have their other end hidden, folded into this node, or of a hidden type");
    const un = (node.un || []).filter((row) => aliveAt({ intervals: row[4] }, state.rev));
    if (un.length) reasons.push(un.length + " sites stayed unresolved, listed below with their reasons");
    if (patterned(node)) reasons.push("the file was read by line patterns at this revision, which find no calls");
    const table = data.snapshot && data.snapshot.languages;
    if (kindAtRev(node) === "file" && table && table[node.lang]) reasons.push("its language " + node.lang + " is read by " + table[node.lang].method + ", which misses " + table[node.lang].misses);
    const closing = aliveAt(node, state.rev) && !raw.length && !un.length ? " Within the analyzed scope no relationship was extracted for it: an absence within the analyzed scope, not proof that no other code calls it." : "";
    return "No relationships in view: " + (reasons.length ? reasons.join("; ") : "nothing is hidden or filtered") + "." + closing;
  }

  /* The measurement report as a block the owner can read and copy, with its dismiss button. */
  function reportBlock() {
    const block = doc.createElement("div");
    block.className = "report";
    const h = doc.createElement("h3");
    h.textContent = "Measurement report";
    block.appendChild(h);
    block.appendChild(actionButton("dismiss report", "remove the report from the panel; it stays in the console", () => { state.measureReport = null; bumpPanel(); }));
    const code = doc.createElement("div");
    code.className = "code";
    code.textContent = JSON.stringify(state.measureReport, null, 1);
    block.appendChild(code);
    return block;
  }

  /* The evidence behind a chosen link: every raw edge it rolls up with its evidence source, status and revisions,
     the test-associated warning where it applies, and every site with its line, rule, status, callee
     or path expression, revisions, statement text, other candidates, the unresolved bases that may supply its member
     first and the bounds that cut its search. */
  function evidenceBlock(edges) {
    const ev = state.evidence;
    const raw = evidenceRaw(edges, ev);
    const relation = RELATION_BY_TYPE[ev.type];
    const block = doc.createElement("div");
    block.className = "evidence";
    const h = doc.createElement("h3");
    h.textContent = "Evidence: " + labelOf(ev.s) + " " + (relation ? relation.out : ev.type) + " " + labelOf(ev.t) + " · " + raw.length + " raw links, " + raw.reduce((n, e) => n + sitesAt(e).length, 0) + " sites";
    block.appendChild(h);
    block.appendChild(actionButton("close evidence", "hide this evidence", () => { state.evidence = null; bumpPanel(); }));
    const note = doc.createElement("div");
    note.className = "meta";
    note.textContent = "A displayed link rolls up every raw link between the nodes folded into its two ends. Each raw link lists the call statements behind it: where, the rule that bound it, its status, and the text.";
    block.appendChild(note);
    const ul = doc.createElement("ul");
    listInto(ul, "ev:" + ev.s + "|" + ev.t + "|" + ev.type, raw, (edge, i) => {
      const li = doc.createElement("li");
      const head = doc.createElement("div");
      head.textContent = edge.s + " → " + edge.t + " · " + edge.type + " · " + (EVIDENCE_TEXT[edge.ev] || edge.ev) + " · " + STATUS_TEXT[statusAt(edge, state.rev)] + " · " + spanText(edge.intervals);
      li.appendChild(head);
      if (edge.ft) {
        const warn = doc.createElement("div");
        warn.className = "warn";
        warn.textContent = "From test-associated code: a call from a test does not show execution, assertions or coverage.";
        li.appendChild(warn);
      }
      const sites = doc.createElement("ul");
      listInto(sites, "sites:" + i + ":" + edge.s + "|" + edge.t + "|" + edge.type, sitesAt(edge), (site) => {
        const row = doc.createElement("li");
        row.className = "site";
        const where = "line " + site.l;
        row.appendChild(doc.createTextNode(where + " · " + site.k + " · " + (STATUS_TEXT[site.st] || site.st) + (site.f ? " · " + site.f : "") + " · " + spanText(site.i)));
        const code = doc.createElement("div");
        code.className = "code";
        code.textContent = site.x;
        row.appendChild(code);
        if (site.c && site.c.length) {
          row.appendChild(doc.createTextNode("candidates: "));
          site.c.forEach((c, n) => {
            if (n > 0) row.appendChild(doc.createTextNode(", "));
            if (index.byId.has(c)) row.appendChild(selectButton(c, labelOf(c)));
            else row.appendChild(doc.createTextNode(c + " (outside the analyzed tree)"));
          });
        }
        if (site.u && site.u.length) {
          row.appendChild(doc.createTextNode(" unresolved bases that may supply it first: "));
          site.u.forEach(([owner, text], n) => {
            row.appendChild(doc.createTextNode((n > 0 ? ", " : "") + text + " of "));
            if (index.byId.has(owner)) row.appendChild(selectButton(owner, labelOf(owner)));
            else row.appendChild(doc.createTextNode(owner));
          });
        }
        if (site.tr && site.tr.length) row.appendChild(doc.createTextNode(" truncated: " + site.tr.map((bound) => TRUNCATION_TEXT[bound] || bound).join("; ")));
        return row;
      });
      li.appendChild(sites);
      return li;
    });
    block.appendChild(ul);
    return block;
  }

  /* The details panel. Nothing selected: the snapshot the graph was built from and how to start. A node: its name
     and crumbs, its identity line with the revision its text is read at, its docstring or body, the relationship
     groups with every list expandable and each link opening its evidence, the calls to itself, the sites the
     extractor could not resolve with their reasons and candidates, an explanation when nothing shows, the reach, and
     the evidence block while one is open. */
  function renderPanel(edges, nb) {
    const title = el("panel-title");
    const crumbs = el("panel-crumbs");
    const body = el("panel-body");
    body.textContent = "";
    if (state.measureReport) body.appendChild(reportBlock());
    if (state.selected === null || !index.byId.has(state.selected)) {
      title.textContent = "Nothing selected";
      crumbs.textContent = "";
      const hint = doc.createElement("div");
      hint.textContent = "Click a node to see its relationships here, each with its evidence. Play steps through the revisions; tick Show changes to see what each one added and removed. Back and Forward retrace the selections and revisions you moved through.";
      body.appendChild(hint);
      const snap = doc.createElement("div");
      snap.className = "snapshot";
      snap.textContent = snapshotText();
      body.appendChild(snap);
      return;
    }
    const node = index.byId.get(state.selected);
    const text = textAtRev(node);
    const alive = aliveAt(node, state.rev);
    title.textContent = labelAtRev(node) + "  [" + kindAtRev(node) + (node.lang ? ", " + node.lang : "") + "]";
    crumbs.textContent = "";
    const chain = chainDown(node.id, index);
    chain.slice(0, -1).forEach((ancestor, position) => {
      if (position > 0) crumbs.appendChild(doc.createTextNode(" / "));
      crumbs.appendChild(selectButton(ancestor, labelOf(ancestor)));
    });
    const meta = doc.createElement("div");
    meta.className = "meta";
    meta.textContent = node.id + " · " + spanText(node.intervals) + " · " + node.desc + " descendants across all revisions · " + (state.expanded.has(node.id) ? "open" : "closed") + " · text as of " + revName(heldRev(node)) + (node.text ? " (" + node.text.length + " variants across revisions)" : "") + methodNote(node);
    body.appendChild(meta);
    if (!alive) {
      const gone = doc.createElement("div");
      gone.className = "meta warn";
      gone.textContent = "Not present at " + revName(state.rev) + ": alive " + spanText(node.intervals) + ". Nothing of it shows at this revision; Back returns to where it was selected.";
      body.appendChild(gone);
    }
    if (text.doc) {
      const full = state.lists.get("doc:" + node.id) === Infinity || text.doc.length <= DOC_LIMIT;
      const block = doc.createElement("div");
      block.className = "doc";
      block.textContent = full ? text.doc : text.doc.slice(0, DOC_LIMIT) + "…";
      body.appendChild(block);
      if (!full) body.appendChild(actionButton("show all " + text.doc.length + " characters", "show the whole docstring or body", () => { state.lists.set("doc:" + node.id, Infinity); bumpPanel(); }));
    }
    const groups = doc.createElement("div");
    groups.className = "groups";
    let groupCount = 0;
    const addGroup = (heading, key, items, describe) => {
      if (!items.length) return;
      groupCount += 1;
      const group = doc.createElement("div");
      group.className = "group-list";
      const h = doc.createElement("h3");
      h.textContent = heading + " (" + items.length + ")";
      group.appendChild(h);
      const ul = doc.createElement("ul");
      listInto(ul, key + ":" + node.id, items, (item) => {
        const li = doc.createElement("li");
        const described = describe(item);
        const target = index.byId.get(described.id);
        li.appendChild(selectButton(target.id, labelOf(target.id) + " [" + kindAtRev(target) + "]" + (described.count > 1 ? " ×" + described.count : "") + (described.gone ? " (removed here)" : "")));
        if (described.edge) {
          const sites = described.edge.raw.reduce((n, e) => n + sitesAt(e).length, 0);
          const open = state.evidence !== null && state.evidence.s === described.edge.s && state.evidence.t === described.edge.t && state.evidence.type === described.edge.type;
          li.appendChild(doc.createTextNode(" "));
          const button = actionButton((open ? "evidence open · " : "evidence · ") + sites + (sites === 1 ? " site" : " sites"), "the call statements behind this link", () => {
            state.evidence = { s: described.edge.s, t: described.edge.t, type: described.edge.type };
            bumpPanel();
          });
          button.className = "evidence-link";
          li.appendChild(button);
        }
        return li;
      });
      group.appendChild(ul);
      groups.appendChild(group);
    };
    if (alive) {
      const kids = (index.children.get(node.id) || []).filter((id) => aliveAt(index.byId.get(id), state.rev));
      addGroup("contains", "kids", kids, (id) => ({ id }));
      for (const relation of RELATIONS) {
        addGroup(relation.out, "out:" + relation.type, edges.filter((e) => e.s === node.id && e.type === relation.type), (e) => ({ id: e.t, count: e.count, gone: e.gone, edge: e }));
        addGroup(relation.in, "in:" + relation.type, edges.filter((e) => e.t === node.id && e.type === relation.type), (e) => ({ id: e.s, count: e.count, gone: e.gone, edge: e }));
      }
      addGroup("calls itself", "self", selfLoops(node), (e) => ({ id: e.s, count: sitesAt(e).length, edge: { s: e.s, t: e.t, type: e.type, raw: [e] } }));
      const un = (node.un || []).filter((row) => aliveAt({ intervals: row[4] }, state.rev));
      if (un.length) {
        groupCount += 1;
        const group = doc.createElement("div");
        group.className = "group-list unresolved";
        const h = doc.createElement("h3");
        h.textContent = "unresolved sites (" + un.length + (node.un_more ? " shown, up to " + node.un_more + " more beyond the stored bound" : "") + ")";
        group.appendChild(h);
        const ul = doc.createElement("ul");
        listInto(ul, "un:" + node.id, un, (row) => {
          const [kind, callee, reason, lines, intervals, cands, total] = row;
          const li = doc.createElement("li");
          const where = lines.length ? (lines.length === 1 ? "line " : "lines ") + lines.join(", ") + (total > lines.length ? " and " + (total - lines.length) + " more" : "") : "line unavailable";
          li.appendChild(doc.createTextNode(kind + " " + callee + " · " + reasonText(reason) + " · " + where + " · " + spanText(intervals)));
          for (const cand of cands) {
            li.appendChild(doc.createTextNode(" candidate: "));
            if (index.byId.has(cand)) li.appendChild(selectButton(cand, labelOf(cand)));
            else li.appendChild(doc.createTextNode(cand + " (outside the analyzed tree)"));
          }
          return li;
        });
        group.appendChild(ul);
        groups.appendChild(group);
      }
    }
    if (!groupCount) {
      const none = doc.createElement("div");
      none.className = "meta empty";
      none.textContent = emptyExplanation(node);
      body.appendChild(none);
    }
    if (nb) {
      const reach = doc.createElement("div");
      reach.className = "meta";
      reach.textContent = "reach within depth " + state.depth + ": " + (nb.forward.size - 1) + " forward, " + (nb.backward.size - 1) + " backward";
      body.appendChild(reach);
    }
    body.appendChild(groups);
    if (state.evidence !== null) body.appendChild(evidenceBlock(edges));
  }
  Object.assign(scope, { renderPanel });
}
