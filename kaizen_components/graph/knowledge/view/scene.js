"use strict";
/* The scene functions over the built data: liveness, the text index per revision, find filters, representatives,
   shown nodes, rolled-up edges with their raw edges, neighbourhoods, degrees and search. Runs once at install over
   env, reading the names earlier files placed there at the top and placing its own shared names there at the end. */
function graphScene(env) {
  function aliveAt(row, rev) {
    for (const interval of row.intervals) {
      if (interval[0] <= rev && (interval[1] === null || rev < interval[1])) return true;
    }
    return false;
  }

  function addedAt(row, rev) {
    return row.intervals.some((interval) => interval[0] === rev);
  }

  function removedAt(row, rev) {
    return row.intervals.some((interval) => interval[1] === rev);
  }

  /* The status of an edge at a revision: the strongest status among its sites alive there, else among every site,
     resolved before candidate, as the store's own status ranks them. */
  function statusAt(edge, rev) {
    const rank = { resolved: 0, candidate: 1 };
    const alive = edge.sites.filter((site) => aliveAt({ intervals: site.i }, rev));
    return (alive.length ? alive : edge.sites).reduce((best, site) => (rank[site.st] < rank[best] ? site.st : best), "candidate");
  }

  function push(map, key, value) {
    const list = map.get(key);
    if (list) list.push(value); else map.set(key, [value]);
  }

  function buildIndex(data) {
    const byId = new Map();
    const children = new Map();
    const outEdges = new Map();
    const inEdges = new Map();
    for (const node of data.nodes) byId.set(node.id, node);
    for (const node of data.nodes) if (node.parent !== null) push(children, node.parent, node.id);
    for (const edge of data.edges) {
      push(outEdges, edge.s, edge);
      push(inEdges, edge.t, edge);
    }
    const textMaps = new Map();
    /* The path, name, docstring or body and identifier names of every node as they read at a revision, lower-cased,
       one map per revision built on first use; texts is the map of the latest revision. */
    const textsAt = (rev) => {
      let map = textMaps.get(rev);
      if (!map) {
        map = new Map();
        for (const node of data.nodes) {
          const t = textAt(node, rev);
          map.set(node.id, (node.id + "\n" + t.label + "\n" + (t.doc || "") + "\n" + (t.names || "")).toLowerCase());
        }
        textMaps.set(rev, map);
      }
      return map;
    };
    return { byId, children, outEdges, inEdges, texts: textsAt(data.revisions.length), textsAt };
  }

  /* A node's label, docstring or body, identifier names and kind as they read at a revision: the variant alive at rev
     when the node's text or kind changed across revisions, else the node's own fields, which are its latest. */
  function textAt(node, rev) {
    if (node.text) {
      for (const variant of node.text) if (aliveAt({ intervals: variant.i }, rev)) return variant;
    }
    return node;
  }

  /* The kind and the label a node held at a revision, the one pair every view surface names and draws a node by. */
  function kindAt(node, rev) {
    return textAt(node, rev).kind || node.kind;
  }

  function labelAt(node, rev) {
    return textAt(node, rev).label;
  }

  function chainDown(id, index) {
    const chain = [];
    let current = id;
    while (current !== null) {
      chain.push(current);
      current = index.byId.get(current).parent;
    }
    chain.reverse();
    return chain;
  }

  /* The words of a find query, lower-cased and split on whitespace; a node matches when its text carries every one of
     them anywhere, in any order. In a word, * stands for any run of characters and ? for one character. */
  function filterWords(query) {
    return (query || "").trim().toLowerCase().split(/\s+/).filter(Boolean);
  }

  /* The test of one word: a plain word is a substring, and a word with * or ? is the pattern those wildcards spell,
     every other character standing for itself. */
  function wordTest(word) {
    if (!/[*?]/.test(word)) return (text) => text.includes(word);
    const source = word.replace(/[.+^${}()|[\]\\]/g, "\\$&").replace(/\*/g, "[\\s\\S]*").replace(/\?/g, "[\\s\\S]");
    const pattern = new RegExp(source);
    return (text) => pattern.test(text);
  }

  function textMatches(text, words) {
    for (const word of words) if (!wordTest(word)(text)) return false;
    return true;
  }

  /* A find query compiled once. Plain: the words of filterWords, every one of which must occur. Regex: the whole query
     as one regular expression, matched case aside, where ^ and $ fit the start and end of a line of the node's text,
     which holds its path, its name, its docstring or section body and its identifier names on their own lines. An
     empty query compiles to null, and a pattern that does not compile keeps its error and is applied as no filter, so
     a half-typed pattern hides nothing. */
  function compileFilter(query, regex) {
    const trimmed = (query || "").trim();
    if (!trimmed) return null;
    if (regex) {
      try {
        const pattern = new RegExp(trimmed, "im");
        return { text: trimmed, regex: true, error: null, words: [], test: (text) => pattern.test(text) };
      } catch (error) {
        return { text: trimmed, regex: true, error: error.message, words: [], test: () => true };
      }
    }
    const words = filterWords(trimmed);
    const tests = words.map(wordTest);
    return { text: words.join(" "), regex: false, error: null, words, test: (text) => tests.every((test) => test(text)) };
  }

  /* The filter argument of the scene functions: a compiled query, a query string taken as plain words, or nothing; a
     pattern that does not compile counts as nothing. */
  function asFilter(filter) {
    if (!filter) return null;
    const compiled = typeof filter === "string" ? compileFilter(filter, false) : filter;
    return compiled !== null && compiled.error === null ? compiled : null;
  }

  /* The nearest shown ancestor-or-self, or null when a hidden language removes the whole branch: walk down from the
     top-level ancestor while each step's parent is expanded and the node's kind is shown. Under a filter the
     expansion is ignored: the representative is the deepest ancestor-or-self whose text the filter matches, with the
     kind and language filters applied, or null when none does. Kinds and texts are those held at rev. */
  function representative(id, index, expanded, kinds, langs, cache, filter, texts, rev) {
    const cached = cache.get(id);
    if (cached !== undefined) return cached;
    const chain = chainDown(id, index);
    if (filter) {
      let deepest = null;
      for (let i = chain.length - 1; i >= 0 && deepest === null; i -= 1) {
        const node = index.byId.get(chain[i]);
        if (kinds.has(kindAt(node, rev)) && (node.lang === null || langs.has(node.lang)) && filter.test(texts.get(node.id))) deepest = chain[i];
      }
      cache.set(id, deepest);
      return deepest;
    }
    let rep = chain[0];
    for (let i = 1; i < chain.length; i += 1) {
      const node = index.byId.get(chain[i]);
      if (node.lang !== null && !langs.has(node.lang)) { rep = null; break; }
      if (expanded.has(chain[i - 1]) && kinds.has(kindAt(node, rev))) rep = chain[i]; else break;
    }
    cache.set(id, rep);
    return rep;
  }

  function shownNodes(data, index, expanded, kinds, langs, rev, filter) {
    const cache = new Map();
    const query = asFilter(filter);
    const texts = query ? index.textsAt(rev) : null;
    const shown = [];
    for (const node of data.nodes) {
      if (!aliveAt(node, rev)) continue;
      if (representative(node.id, index, expanded, kinds, langs, cache, query, texts, rev) === node.id) shown.push(node);
    }
    return shown;
  }

  /* Relationship edges rolled up to their shown representatives and aggregated per source, target and type, each
     keeping the raw edges it rolls up so their sites stay reachable. With gone false: the edges alive at rev, counting
     those that first appear at rev. With gone true: the edges alive at the previous revision and absent at rev, which
     draw as removed. */
  function rollupEdges(data, index, expanded, kinds, langs, rev, types, gone, filter) {
    const cache = new Map();
    const query = asFilter(filter);
    const held = gone ? rev - 1 : rev;
    const texts = query ? index.textsAt(held) : null;
    const agg = new Map();
    for (const edge of data.edges) {
      if (!types.has(edge.type)) continue;
      const alive = aliveAt(edge, rev);
      if (gone ? (alive || rev <= 1 || !aliveAt(edge, rev - 1)) : !alive) continue;
      const s = representative(edge.s, index, expanded, kinds, langs, cache, query, texts, held);
      const t = representative(edge.t, index, expanded, kinds, langs, cache, query, texts, held);
      if (s === null || t === null || s === t) continue;
      const key = s + "\u0001" + t + "\u0001" + edge.type;
      const added = !gone && addedAt(edge, rev) ? 1 : 0;
      const current = agg.get(key);
      if (current) {
        current.count += 1;
        current.added += added;
        current.raw.push(edge);
      } else {
        agg.set(key, { s, t, type: edge.type, count: 1, added, gone: Boolean(gone), raw: [edge] });
      }
    }
    return Array.from(agg.values());
  }

  /* Nodes alive at the previous revision and absent at rev whose representative is themselves: they draw as removed
     at their last position. */
  function vanishedNodes(data, index, expanded, kinds, langs, rev, filter) {
    if (rev <= 1) return [];
    const cache = new Map();
    const query = asFilter(filter);
    const texts = query ? index.textsAt(rev - 1) : null;
    const gone = [];
    for (const node of data.nodes) {
      if (aliveAt(node, rev) || !aliveAt(node, rev - 1)) continue;
      if (representative(node.id, index, expanded, kinds, langs, cache, query, texts, rev - 1) === node.id) gone.push(node);
    }
    return gone;
  }

  /* Parent-to-child lines among the shown nodes. */
  function structureEdges(shown, index) {
    const ids = new Set(shown.map((node) => node.id));
    const edges = [];
    for (const node of shown) {
      if (node.parent !== null && ids.has(node.parent)) edges.push({ s: node.parent, t: node.id, type: "structure", count: 1 });
    }
    return edges;
  }

  /* Breadth-first distances from start over rolled-up edges, forward along s->t and backward along t->s. */
  function neighbourhood(edges, start, depth) {
    const out = new Map();
    const inn = new Map();
    for (const edge of edges) {
      push(out, edge.s, edge.t);
      push(inn, edge.t, edge.s);
    }
    const walk = (adjacency) => {
      const dist = new Map([[start, 0]]);
      let frontier = [start];
      for (let d = 1; d <= depth && frontier.length; d += 1) {
        const next = [];
        for (const id of frontier) {
          for (const other of adjacency.get(id) || []) {
            if (!dist.has(other)) {
              dist.set(other, d);
              next.push(other);
            }
          }
        }
        frontier = next;
      }
      return dist;
    };
    return { forward: walk(out), backward: walk(inn) };
  }

  /* Out, in and total link counts per node over rolled-up edges, weighted by the underlying edge count. */
  function degrees(edges) {
    const map = new Map();
    const get = (id) => {
      let d = map.get(id);
      if (!d) { d = { out: 0, in: 0, total: 0 }; map.set(id, d); }
      return d;
    };
    for (const edge of edges) {
      const s = get(edge.s), t = get(edge.t);
      s.out += edge.count;
      s.total += edge.count;
      t.in += edge.count;
      t.total += edge.count;
    }
    return map;
  }

  function topConnected(edges, limit) {
    return Array.from(degrees(edges), ([id, d]) => ({ id, out: d.out, in: d.in, total: d.total }))
      .sort((a, b) => b.total - a.total || (a.id < b.id ? -1 : 1))
      .slice(0, limit);
  }

  /* Alive nodes matching a query by the label each held at rev: for plain words without wildcards the exact label
     first and then a label prefix, then for any query the label matched, the id matched and, when the index texts are
     given, the path, name, docstring, section body or identifiers matched. With regex true the query is one regular
     expression, and a pattern that does not compile lists nothing. */
  function searchNodes(data, query, rev, limit, texts, regex) {
    const compiled = compileFilter(query, Boolean(regex));
    if (compiled === null || compiled.error !== null) return [];
    const exact = !compiled.regex && !/[*?]/.test(compiled.text) ? compiled.text : null;
    const hits = [];
    for (const node of data.nodes) {
      if (!aliveAt(node, rev)) continue;
      const label = labelAt(node, rev).toLowerCase();
      let score;
      if (exact !== null && label === exact) score = 0;
      else if (exact !== null && label.startsWith(exact)) score = 1;
      else if (compiled.test(label)) score = 2;
      else if (compiled.test(node.id.toLowerCase())) score = 3;
      else if (texts && compiled.test(texts.get(node.id))) score = 4;
      else continue;
      hits.push({ node, score, label });
    }
    hits.sort((a, b) => a.score - b.score || a.label.length - b.label.length || (a.node.id < b.node.id ? -1 : 1));
    return hits.slice(0, limit).map((h) => h.node);
  }
  Object.assign(env, { addedAt, aliveAt, asFilter, buildIndex, chainDown, compileFilter, degrees, filterWords, kindAt,
    labelAt, neighbourhood, removedAt, representative, rollupEdges, searchNodes, shownNodes, statusAt, structureEdges,
    textAt, textMatches, topConnected, vanishedNodes, wordTest });
}
