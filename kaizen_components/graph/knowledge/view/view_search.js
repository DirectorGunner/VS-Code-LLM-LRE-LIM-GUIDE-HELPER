"use strict";
/* The find box and the marks panel. Runs once per view over scope, which carries the install names plus doc and data,
   reading the names earlier files placed there at the top and placing its own shared names there at the end; a name a
   later file declares is read from scope where it is used. */
function viewSearch(scope) {
  const { ADDED, BACKWARD, BOTH, FORWARD, REMOVED, SEARCH_LIMIT, SELECTED, STRUCTURE_COLOR, compileFilter, data, doc,
    el, index, kindAtRev, labelAtRev, markDirty, searchNodes, state } = scope;
  /* Typing in the find box lists the ranked matches and filters the view to the nodes the query matches: every word
     of it, with * and ? as wildcards, or, with Regex ticked, the one regular expression it spells. */
  function renderSearch() {
    const results = el("search-results");
    results.textContent = "";
    const regex = el("regex").checked;
    const query = compileFilter(el("search").value, regex);
    const term = query === null ? "" : query.text;
    if (term !== state.filter || regex !== state.regex) {
      state.filter = term;
      state.regex = regex;
      state.query = query;
      markDirty();
    }
    const hits = searchNodes(data, el("search").value, state.rev, SEARCH_LIMIT, index.textsAt(state.rev), regex);
    if (!hits.length) {
      results.className = "";
      return;
    }
    for (const hit of hits) {
      const button = doc.createElement("button");
      button.type = "button";
      button.textContent = labelAtRev(hit) + "  ";
      const kind = doc.createElement("span");
      kind.className = "kind";
      kind.textContent = "[" + kindAtRev(hit) + (hit.lang ? " " + hit.lang : "") + "] " + hit.id;
      button.appendChild(kind);
      button.addEventListener("click", () => {
        scope.select(hit.id, true);
        results.className = "";
      });
      results.appendChild(button);
    }
    results.className = "open";
  }

  /* The marks panel explains the rings and the structure line; kinds, languages and link types carry their own mark
     on their filter chips, so no separate legend repeats them. */
  function buildMarks() {
    const marks = el("marks");
    marks.textContent = "";
    const items = [
      { cls: "ring", color: SELECTED, text: "selected" }, { cls: "ring", color: FORWARD, text: "reached from it" },
      { cls: "ring", color: BACKWARD, text: "reaches it" }, { cls: "ring", color: BOTH, text: "both ways" },
      { cls: "ring", color: ADDED, text: "added at this revision" }, { cls: "ring", color: REMOVED, text: "removed at this revision" },
      { cls: "line", color: STRUCTURE_COLOR, text: "contains" }
    ];
    for (const item of items) {
      const span = doc.createElement("span");
      span.className = "item";
      const mark = doc.createElement("span");
      mark.className = item.cls;
      mark.style.color = item.color;
      mark.style.background = item.cls === "line" ? item.color : "";
      span.appendChild(mark);
      span.appendChild(doc.createTextNode(item.text));
      marks.appendChild(span);
    }
  }
  Object.assign(scope, { buildMarks, renderSearch });
}
