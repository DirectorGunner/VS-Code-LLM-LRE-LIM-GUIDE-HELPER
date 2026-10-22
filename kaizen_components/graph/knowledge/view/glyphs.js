"use strict";
/* The glyphs and icons of the shape language, projection, radii, colours, and the stroke and shape batches. Runs once
   at install over env, reading the names earlier files placed there at the top and placing its own shared names there
   at the end. */
function graphGlyphs(env) {
  const { ICON_MIN, KIND_STYLE, LABEL_HALO, LABEL_INK, LANG_COLOR, PACKAGE_COLOR, ZOOM_MAX, ZOOM_MIN, planeContainer,
    shade } = env;
  /* The outline of a gear as a path: each tooth rises from the root radius to the outer radius over half its pitch. */
  function gearPath(ctx, x, y, r, teeth, root) {
    const pitch = Math.PI * 2 / teeth;
    ctx.beginPath();
    for (let i = 0; i < teeth * 4; i += 1) {
      const q = i % 4;
      const radius = q === 1 || q === 2 ? r : r * root;
      const angle = (Math.floor(i / 4) + q * 0.25) * pitch;
      if (i === 0) ctx.moveTo(x + Math.cos(angle) * radius, y + Math.sin(angle) * radius);
      else ctx.lineTo(x + Math.cos(angle) * radius, y + Math.sin(angle) * radius);
    }
    ctx.closePath();
  }

  /* The face of a gear: the toothed disc with its hub hole. */
  function gearFace(ctx, x, y, r, fill) {
    ctx.fillStyle = fill;
    gearPath(ctx, x, y, r, r >= 7 ? 8 : 6, 0.74);
    ctx.fill();
    ctx.fillStyle = LABEL_HALO;
    ctx.beginPath(); ctx.arc(x, y, r * 0.3, 0, Math.PI * 2); ctx.fill();
  }

  /* An open clock face: a dark dial under a bezel, two gears of the movement showing through, twelve ticks when there
     is room, and the hour and minute hands. */
  function clockFace(ctx, x, y, r, fill) {
    const rim = Math.max(1, r * 0.14);
    ctx.fillStyle = shade(fill, 0.3);
    ctx.beginPath(); ctx.arc(x, y, r, 0, Math.PI * 2); ctx.fill();
    ctx.strokeStyle = fill;
    ctx.lineWidth = rim;
    ctx.beginPath(); ctx.arc(x, y, r - rim / 2, 0, Math.PI * 2); ctx.stroke();
    ctx.fillStyle = shade(fill, 1.2);
    gearPath(ctx, x - r * 0.3, y + r * 0.12, r * 0.36, 6, 0.7); ctx.fill();
    gearPath(ctx, x + r * 0.34, y - r * 0.26, r * 0.24, 5, 0.7); ctx.fill();
    if (r >= 6) {
      ctx.strokeStyle = shade(fill, 1.5);
      ctx.lineWidth = 1;
      ctx.beginPath();
      for (let i = 0; i < 12; i += 1) {
        const a = i * Math.PI / 6, inner = i % 3 === 0 ? 0.7 : 0.8;
        ctx.moveTo(x + Math.cos(a) * r * inner, y + Math.sin(a) * r * inner);
        ctx.lineTo(x + Math.cos(a) * r * 0.9, y + Math.sin(a) * r * 0.9);
      }
      ctx.stroke();
    }
    ctx.strokeStyle = LABEL_INK;
    ctx.lineWidth = Math.max(1, r * 0.08);
    ctx.beginPath();
    ctx.moveTo(x, y); ctx.lineTo(x, y - r * 0.62);
    ctx.moveTo(x, y); ctx.lineTo(x + r * 0.42, y + r * 0.22);
    ctx.stroke();
  }

  /* The flat icon of a kind for the two-dimensional view and the filter chips, the same shape language without depth:
     a crate face with its lid band and straps, a sheet with a folded corner and the language band at its foot, an open
     clock face with gears, a gear, or a bookmark ribbon for a section. */
  function drawIcon(ctx, glyph, x, y, r, fill, band) {
    if (glyph === "crate") {
      ctx.fillStyle = fill;
      ctx.beginPath(); ctx.rect(x - r, y - r, 2 * r, 2 * r); ctx.fill();
      ctx.fillStyle = shade(fill, 0.7);
      ctx.fillRect(x - r, y - r, 2 * r, Math.max(1, r * 0.4));
      if (r >= 5) {
        ctx.strokeStyle = shade(fill, 0.4);
        ctx.lineWidth = Math.max(1, r * 0.14);
        ctx.beginPath();
        ctx.moveTo(x - r * 0.45, y - r); ctx.lineTo(x - r * 0.45, y + r);
        ctx.moveTo(x + r * 0.45, y - r); ctx.lineTo(x + r * 0.45, y + r);
        ctx.stroke();
      }
    } else if (glyph === "sheet") {
      const w = r * 0.75, fold = Math.max(1.5, r * 0.35), foot = Math.max(1.5, r * 0.28);
      ctx.fillStyle = fill;
      ctx.beginPath(); ctx.moveTo(x - w, y - r); ctx.lineTo(x + w - fold, y - r); ctx.lineTo(x + w, y - r + fold); ctx.lineTo(x + w, y + r); ctx.lineTo(x - w, y + r); ctx.closePath(); ctx.fill();
      ctx.fillStyle = shade(fill, 0.7);
      ctx.beginPath(); ctx.moveTo(x + w - fold, y - r); ctx.lineTo(x + w - fold, y - r + fold); ctx.lineTo(x + w, y - r + fold); ctx.closePath(); ctx.fill();
      if (band) {
        ctx.fillStyle = band;
        ctx.fillRect(x - w, y + r - foot, 2 * w, foot);
      }
      if (r >= 7) {
        ctx.strokeStyle = shade(fill, 0.6);
        ctx.lineWidth = 1;
        ctx.beginPath();
        for (let i = 1; i <= 3; i += 1) {
          const ly = y - r + fold + i * (2 * r - fold - foot) / 4;
          ctx.moveTo(x - w * 0.7, ly); ctx.lineTo(x + w * 0.7, ly);
        }
        ctx.stroke();
      }
    } else if (glyph === "clock") {
      clockFace(ctx, x, y, r, fill);
    } else if (glyph === "gear") {
      gearFace(ctx, x, y, r, fill);
    } else {
      const w = r * 0.62, notch = Math.max(1.5, r * 0.45);
      ctx.fillStyle = fill;
      ctx.beginPath(); ctx.moveTo(x - w, y - r); ctx.lineTo(x + w, y - r); ctx.lineTo(x + w, y + r); ctx.lineTo(x, y + r - notch); ctx.lineTo(x - w, y + r); ctx.closePath(); ctx.fill();
      if (r >= 5) {
        ctx.fillStyle = shade(fill, 0.6);
        ctx.fillRect(x - w, y - r * 0.55, 2 * w, Math.max(1, r * 0.22));
      }
    }
  }

  /* The three-dimensional glyph of a kind: a cargo crate with straps, a standing sheet with a folded corner and the
     language band at its foot, an open clock face with gears on a case, a gear with its extruded side, or a bookmark ribbon for a section. */
  function drawGlyph(ctx, glyph, x, y, r, fill, band) {
    if (glyph === "crate") {
      const w = r * 0.87, h = r * 0.5;
      ctx.fillStyle = shade(fill, 1.35);
      ctx.beginPath(); ctx.moveTo(x, y - r); ctx.lineTo(x + w, y - h); ctx.lineTo(x, y); ctx.lineTo(x - w, y - h); ctx.closePath(); ctx.fill();
      ctx.fillStyle = fill;
      ctx.beginPath(); ctx.moveTo(x - w, y - h); ctx.lineTo(x, y); ctx.lineTo(x, y + r); ctx.lineTo(x - w, y + h); ctx.closePath(); ctx.fill();
      ctx.fillStyle = shade(fill, 0.62);
      ctx.beginPath(); ctx.moveTo(x, y); ctx.lineTo(x + w, y - h); ctx.lineTo(x + w, y + h); ctx.lineTo(x, y + r); ctx.closePath(); ctx.fill();
      if (r >= 6) {
        ctx.strokeStyle = shade(fill, 0.4);
        ctx.lineWidth = Math.max(1, r * 0.13);
        ctx.beginPath();
        ctx.moveTo(x - w / 2, y - h / 2); ctx.lineTo(x + w / 2, y - r + h / 2);
        ctx.moveTo(x - w / 2, y - h / 2); ctx.lineTo(x - w / 2, y + r - h / 2);
        ctx.moveTo(x + w / 2, y - h / 2); ctx.lineTo(x - w / 2, y - r + h / 2);
        ctx.moveTo(x + w / 2, y - h / 2); ctx.lineTo(x + w / 2, y + r - h / 2);
        ctx.stroke();
      }
    } else if (glyph === "sheet") {
      const w = r * 0.72, h = r, fold = Math.max(1.5, r * 0.32), d = Math.max(1, r * 0.14), foot = Math.max(1.5, r * 0.3);
      ctx.fillStyle = shade(fill, 0.45);
      ctx.fillRect(x - w + d, y - h + d, 2 * w, 2 * h);
      ctx.fillStyle = fill;
      ctx.beginPath(); ctx.moveTo(x - w, y - h); ctx.lineTo(x + w - fold, y - h); ctx.lineTo(x + w, y - h + fold); ctx.lineTo(x + w, y + h); ctx.lineTo(x - w, y + h); ctx.closePath(); ctx.fill();
      ctx.fillStyle = shade(fill, 0.7);
      ctx.beginPath(); ctx.moveTo(x + w - fold, y - h); ctx.lineTo(x + w - fold, y - h + fold); ctx.lineTo(x + w, y - h + fold); ctx.closePath(); ctx.fill();
      if (band) {
        ctx.fillStyle = band;
        ctx.fillRect(x - w, y + h - foot, 2 * w, foot);
      }
      if (r >= 8) {
        ctx.strokeStyle = shade(fill, 0.6);
        ctx.lineWidth = 1;
        ctx.beginPath();
        for (let i = 1; i <= 3; i += 1) {
          const ly = y - h + fold + i * (2 * h - fold - foot) / 4;
          ctx.moveTo(x - w * 0.7, ly); ctx.lineTo(x + w * 0.7, ly);
        }
        ctx.stroke();
      }
    } else if (glyph === "clock") {
      const lift = Math.max(1, r * 0.22);
      ctx.fillStyle = shade(fill, 0.5);
      ctx.beginPath(); ctx.arc(x + lift * 0.6, y + lift, r, 0, Math.PI * 2); ctx.fill();
      clockFace(ctx, x, y, r, fill);
    } else if (glyph === "gear") {
      const lift = Math.max(1, r * 0.22);
      ctx.fillStyle = shade(fill, 0.5);
      gearPath(ctx, x + lift * 0.6, y + lift, r, r >= 7 ? 8 : 6, 0.74); ctx.fill();
      gearFace(ctx, x, y, r, fill);
      if (r >= 6) {
        ctx.strokeStyle = shade(fill, 1.5);
        ctx.lineWidth = Math.max(1, r * 0.1);
        ctx.beginPath(); ctx.arc(x, y, r * 0.52, Math.PI * 1.1, Math.PI * 1.7); ctx.stroke();
      }
    } else {
      const w = r * 0.62, notch = Math.max(1.5, r * 0.45), d = Math.max(1, r * 0.14);
      ctx.fillStyle = shade(fill, 0.45);
      ctx.beginPath(); ctx.moveTo(x - w + d, y - r + d); ctx.lineTo(x + w + d, y - r + d); ctx.lineTo(x + w + d, y + r + d); ctx.lineTo(x + d, y + r - notch + d); ctx.lineTo(x - w + d, y + r + d); ctx.closePath(); ctx.fill();
      ctx.fillStyle = fill;
      ctx.beginPath(); ctx.moveTo(x - w, y - r); ctx.lineTo(x + w, y - r); ctx.lineTo(x + w, y + r); ctx.lineTo(x, y + r - notch); ctx.lineTo(x - w, y + r); ctx.closePath(); ctx.fill();
      if (r >= 5) {
        ctx.fillStyle = shade(fill, 0.6);
        ctx.fillRect(x - w, y - r * 0.55, 2 * w, Math.max(1, r * 0.22));
      }
    }
  }

  function project3d(point, cam) {
    const cy = Math.cos(cam.yaw), sy = Math.sin(cam.yaw), cp = Math.cos(cam.pitch), sp = Math.sin(cam.pitch);
    const x1 = point.x * cy + point.z * sy;
    const z1 = -point.x * sy + point.z * cy;
    const y2 = point.y * cp - z1 * sp;
    const z2 = point.y * sp + z1 * cp;
    return { x: cam.cx + x1 * cam.zoom + cam.panX, y: cam.cy - y2 * cam.zoom + cam.panY, depth: z2 };
  }

  function project2d(point, cam) {
    return { x: cam.cx + point.x2 * cam.zoom + cam.panX, y: cam.cy - point.y2 * cam.zoom + cam.panY, depth: 0 };
  }

  /* A node's radius and colour by the kind it held at the revision drawn, which the caller reads with kindAt. */
  function nodeRadius(node, kind, zoom) {
    const style = KIND_STYLE[kind] || KIND_STYLE.function;
    const grow = kind === "package" ? 1 + 0.35 * Math.log2(1 + node.desc) : 1;
    return style.size * grow * Math.max(0.6, Math.min(2.5, Math.sqrt(zoom)));
  }

  function nodeColor(node, kind) {
    if (kind === "package") return PACKAGE_COLOR;
    return LANG_COLOR[node.lang] || "#9aa3ae";
  }

  /* The icon radius of a node in the flat view, sized by its cell or by its box header, or null when the cell is too
     small for an icon and the flat shape draws instead. */
  function flatRadius(node, plane, zoom) {
    const units = planeContainer(node, plane) ? (plane.pad + plane.header) * 0.4 : plane.cell * 0.42;
    const r = units * zoom;
    return r >= ICON_MIN ? r : null;
  }

  function drawShape(ctx, shape, x, y, r) {
    ctx.beginPath();
    if (shape === "square") {
      ctx.rect(x - r, y - r, 2 * r, 2 * r);
    } else if (shape === "triangle") {
      ctx.moveTo(x, y - r);
      ctx.lineTo(x + r, y + r);
      ctx.lineTo(x - r, y + r);
      ctx.closePath();
    } else {
      ctx.arc(x, y, r, 0, Math.PI * 2);
    }
    ctx.fill();
  }

  /* Zoom a camera to a new factor around a canvas point so that the point keeps its place; floor is the view's zoom
     floor, ZOOM_MIN unless given. */
  function zoomAt(camera, x, y, zoom, floor) {
    const next = Math.max(floor === undefined ? ZOOM_MIN : floor, Math.min(ZOOM_MAX, zoom));
    const scale = next / camera.zoom;
    camera.panX = x - camera.cx - (x - camera.cx - camera.panX) * scale;
    camera.panY = y - camera.cy - (y - camera.cy - camera.panY) * scale;
    camera.zoom = next;
  }

  /* Whether a screen rectangle touches the stage widened by a margin on every side. */
  function onStage(left, top, right, bottom, stage, margin) {
    return right >= -margin && left <= stage.width + margin && bottom >= -margin && top <= stage.height + margin;
  }

  /* Whether a run of screen points, a straight link or a curve's control polygon, touches the stage widened by a
     margin, judged by the run's bounding box. */
  function runOnStage(points, stage, margin) {
    let minX = Infinity, maxX = -Infinity, minY = Infinity, maxY = -Infinity;
    for (const p of points) {
      if (p.x < minX) minX = p.x;
      if (p.x > maxX) maxX = p.x;
      if (p.y < minY) minY = p.y;
      if (p.y > maxY) maxY = p.y;
    }
    return onStage(minX, minY, maxX, maxY, stage, margin);
  }

  /* The closed outline of a rectangle as a run of five points. */
  function rectRun(x, y, w, h) {
    return [{ x, y }, { x: x + w, y }, { x: x + w, y: y + h }, { x, y: y + h }, { x, y }];
  }

  /* The width of a link line grows with its count up to three pixels. */
  function linkWidth(edge) {
    return Math.min(3, 0.8 + Math.log2(edge.count));
  }

  /* A run added to the stroke batch of its colour, opacity and width; opacity rounds to fiftieths and width to tenths
     so that a frame strokes a few batches instead of one path per link. */
  function batchAdd(batches, color, alpha, width, run) {
    const a = Math.round(Math.max(0.02, Math.min(1, alpha)) * 50) / 50;
    const w = Math.round(width * 10) / 10;
    const key = color + "|" + a + "|" + w;
    let batch = batches.get(key);
    if (!batch) {
      batch = { color, alpha: a, width: w, runs: [] };
      batches.set(key, batch);
    }
    batch.runs.push(run);
  }

  /* One run of a path: straight segments, or when curved and the run has three or more points a smooth curve through
     the midpoints of its control polygon from the first point to the last. */
  function tracePath(g, pts, curved) {
    g.moveTo(pts[0].x, pts[0].y);
    const end = pts.length - 1;
    if (!curved || end <= 1) {
      for (let i = 1; i <= end; i += 1) g.lineTo(pts[i].x, pts[i].y);
      return;
    }
    for (let i = 1; i < end; i += 1) {
      const next = pts[i + 1];
      const last = i === end - 1;
      g.quadraticCurveTo(pts[i].x, pts[i].y, last ? next.x : (pts[i].x + next.x) / 2, last ? next.y : (pts[i].y + next.y) / 2);
    }
  }

  /* Strokes every batch as one path and empties the map. Runs that overlap inside one batch no longer add their
     opacities as separate strokes did. */
  function batchFlush(g, batches, curved) {
    for (const batch of batches.values()) {
      g.globalAlpha = batch.alpha;
      g.strokeStyle = batch.color;
      g.lineWidth = batch.width;
      g.beginPath();
      for (const run of batch.runs) tracePath(g, run, curved);
      g.stroke();
    }
    batches.clear();
  }

  /* A filled shape added to the batch of its shape, colour and opacity: a rect by its corner and size, a square,
     triangle, circle or dot by its centre and radius. */
  function shapeBatchAdd(batches, shape, color, alpha, x, y, w, h) {
    const a = Math.round(Math.max(0.02, Math.min(1, alpha)) * 50) / 50;
    const key = shape + "|" + color + "|" + a;
    let batch = batches.get(key);
    if (!batch) {
      batch = { shape, color, alpha: a, items: [] };
      batches.set(key, batch);
    }
    batch.items.push({ x, y, w, h });
  }

  /* Fills every shape batch as one path and empties the map. */
  function shapeBatchFlush(g, batches) {
    for (const batch of batches.values()) {
      g.globalAlpha = batch.alpha;
      g.fillStyle = batch.color;
      g.beginPath();
      for (const s of batch.items) {
        if (batch.shape === "rect") g.rect(s.x, s.y, s.w, s.h);
        else if (batch.shape === "square") g.rect(s.x - s.w, s.y - s.h, 2 * s.w, 2 * s.h);
        else if (batch.shape === "triangle") { g.moveTo(s.x, s.y - s.h); g.lineTo(s.x + s.w, s.y + s.h); g.lineTo(s.x - s.w, s.y + s.h); g.closePath(); }
        else { g.moveTo(s.x + s.w, s.y); g.arc(s.x, s.y, s.w, 0, Math.PI * 2); }
      }
      g.fill();
    }
    batches.clear();
  }
  Object.assign(env, { batchAdd, batchFlush, drawGlyph, drawIcon, drawShape, flatRadius, gearPath, linkWidth,
    nodeColor, nodeRadius, onStage, project2d, project3d, rectRun, runOnStage, shapeBatchAdd, shapeBatchFlush,
    tracePath, zoomAt });
}
