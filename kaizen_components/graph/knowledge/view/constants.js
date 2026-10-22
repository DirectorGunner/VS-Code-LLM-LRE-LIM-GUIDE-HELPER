"use strict";
/* The constants of the view: the shape language per kind, the colours per language, the
   relations, the camera homes and rates, the level thresholds and the timing bounds. Runs once at install over env,
   reading the names earlier files placed there at the top and placing its own shared names there at the end. */
function graphConstants(env) {
  /* Shape language: one symbol per kind, drawn as a shaded glyph in the three-dimensional view and as a flat icon in
     the two-dimensional view and on the filter chips, the flat shape it falls back to when too small, and the kind
     colour. */
  const KIND_STYLE = {
    package: { shape: "square", glyph: "crate", size: 5.0, color: "#c98d4e" },
    file: { shape: "circle", glyph: "sheet", size: 3.4, color: "#e6ebf0" },
    class: { shape: "triangle", glyph: "clock", size: 2.6, color: "#a985ff" },
    function: { shape: "dot", glyph: "gear", size: 1.9, color: "#2ec4b6" },
    section: { shape: "dot", glyph: "ribbon", size: 1.7, color: "#f78fb3" }
  };
  /* File languages. */
  const LANG_COLOR = {
    python: "#c3a6ff", typescript: "#6ea8fe", javascript: "#f7d154", powershell: "#2dd4bf", shell: "#a3e635",
    markdown: "#f9a8d4", config: "#fb923c", web: "#f472b6", sql: "#f87171", text: "#9aa3ae"
  };
  const OTHER_COLOR = "#9aa3ae";
  const PACKAGE_COLOR = "#22c8ff";
  /* Calls come from static source analysis. Test-associated calls do not imply execution. */
  const RELATIONS = [
    { type: "calls", out: "calls", in: "called by", color: "#ff6b81", ev: "static" }
  ];
  const RELATION_BY_TYPE = Object.fromEntries(RELATIONS.map((r) => [r.type, r]));
  const EVIDENCE_TEXT = { static: "static analysis of the source" };
  const STATUS_TEXT = { resolved: "resolved to one definition", candidate: "a candidate, not a resolved target" };
  const STRUCTURE_COLOR = "#3a3f47";
  const SELECTED = "#e6ffff";
  const FORWARD = "#22c8ff";
  const BACKWARD = "#ffd166";
  const BOTH = "#ffffff";
  const HOVER = "#e6ffff";
  const ADDED = "#4fc08d";
  const REMOVED = "#ef6b73";
  const LABEL_INK = "#eef1f5";
  const LABEL_HALO = "#121416";
  const GHOST = 0.06;
  const CYCLE_MS = 1500;
  /* The turn of the three-dimensional view while playing, in radians per second of elapsed time; a callback interval
     longer than DT_MAX milliseconds turns the view as if it were DT_MAX, so a resumed animation never jumps. */
  const ROTATE_RATE = 0.24;
  const DT_MAX = 100;
  /* A callback interval above this many milliseconds counts as long in the readout; it is not a dropped frame count. */
  const LONG_INTERVAL_MS = 50;
  const TIMING_FRAMES = 60;
  /* The flat plane is far larger than the sphere, so the flat view has its own zoom floor well below its fit. */
  const ZOOM_MIN = 0.05, ZOOM_MIN_FLAT = 0.004;
  const ZOOM_MAX = 40;
  const TOP_COUNT = 8;
  const SEARCH_LIMIT = 10;
  const DOC_LIMIT = 600;
  /* Every list in the details panel shows this many items and a button for the next this many. */
  const LIST_STEP = 40;
  const HISTORY_LIMIT = 100;
  const FIT_MARGIN = 60;
  const GLYPH_MIN = 2.5;
  const ICON_MIN = 6;
  const REST_LINKS = 700;
  /* How far a flat link's inner control points keep to their containers' centres, the rest being pulled toward the
     straight line between its ends. */
  const BUNDLE = 0.8;
  const PANEL_MIN = 80;
  const PANEL_DEFAULT = 200;
  const CALLOUT_FILL = "rgba(18, 20, 22, 0.85)";
  const MONO = "\"Cascadia Mono\", Consolas, monospace";
  const DOCK_GAP = 8;
  const PANEL_KEYS = ["time", "kinds", "langs", "rels", "find", "marks", "help", "view", "level"];
  const HOME3 = { yaw: 0.6, pitch: 0.35, zoom: 1.4, panX: 0, panY: 0 };
  const HOME2 = { zoom: 0.9, panX: 0, panY: 0 };
  /* How far beyond the stage edge, in pixels, a node, box or link still draws, so nothing pops at the edge. */
  const CULL_MARGIN = 24;
  /* The largest symbol radius stamped from a sprite; a larger symbol draws in place. */
  const SPRITE_MAX = 48;
  const SPRITE_LIMIT = 2000;
  /* The darkness laid over the drawn layer under a hover, before the hovered node's own links draw on top. */
  const VEIL = 0.65;
  /* How long after the last wheel, pinch or pan event the flat view redraws its layer, in milliseconds. */
  const SETTLE_MS = 120;
  Object.assign(env, { ADDED, BACKWARD, BOTH, BUNDLE, CALLOUT_FILL, CULL_MARGIN, CYCLE_MS, DOCK_GAP, DOC_LIMIT,
    DT_MAX, EVIDENCE_TEXT, FIT_MARGIN, FORWARD, GHOST, GLYPH_MIN, HISTORY_LIMIT, HOME2, HOME3, HOVER, ICON_MIN,
    KIND_STYLE, LABEL_HALO, LABEL_INK, LANG_COLOR, LIST_STEP, LONG_INTERVAL_MS, MONO, PACKAGE_COLOR, PANEL_DEFAULT,
    PANEL_KEYS, PANEL_MIN, RELATIONS, RELATION_BY_TYPE, REMOVED, REST_LINKS, ROTATE_RATE, SEARCH_LIMIT, SELECTED,
    SETTLE_MS, SPRITE_LIMIT, SPRITE_MAX, STATUS_TEXT, STRUCTURE_COLOR, TIMING_FRAMES, TOP_COUNT, VEIL, ZOOM_MAX,
    ZOOM_MIN, ZOOM_MIN_FLAT });
}
