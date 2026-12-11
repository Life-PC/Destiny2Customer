/* D2 MOBIUS — pixel-art core (pure JS: works in the browser and in Node)
 * - rasterize(): build a sprite from layered shapes (ellipse / rect / polygon / thick line) into
 *   material rows — smooth curves and tapers that are hard to hand-type as ASCII
 * - shadeRows(): material rows → RGBA with hue-shifted 5-tone ramps, top-left bevel light,
 *   auto outline and selective (internal) outlines
 * - GUARDIANS: 64px Titan / Hunter / Warlock (3/4 view facing right, ~4.5 heads tall),
 *   after spyKles' Destiny pixel art
 */
(function (root) {
  'use strict';

  // ---------------- color ----------------
  function hexToRgb(hex) { const n = parseInt(hex.slice(1), 16); return [n >> 16, (n >> 8) & 255, n & 255]; }
  function shadeHex(hex, amt) {
    const f = v => Math.max(0, Math.min(255, v + amt));
    const [r, g, b] = hexToRgb(hex);
    return '#' + ((1 << 24) | (f(r) << 16) | (f(g) << 8) | f(b)).toString(16).slice(1);
  }
  function hexToHsl(hex) {
    const [R, G, B] = hexToRgb(hex).map(v => v / 255);
    const mx = Math.max(R, G, B), mn = Math.min(R, G, B);
    let h = 0, s = 0;
    const l = (mx + mn) / 2;
    if (mx !== mn) {
      const d = mx - mn;
      s = l > 0.5 ? d / (2 - mx - mn) : d / (mx + mn);
      h = mx === R ? (G - B) / d + (G < B ? 6 : 0) : mx === G ? (B - R) / d + 2 : (R - G) / d + 4;
      h /= 6;
    }
    return [h * 360, s, l];
  }
  function hslToHex(h, s, l) {
    h = ((h % 360) + 360) % 360 / 360;
    s = Math.max(0, Math.min(1, s)); l = Math.max(0, Math.min(1, l));
    const f = t => {
      t = (t + 1) % 1;
      const q = l < 0.5 ? l * (1 + s) : l + s - l * s, p = 2 * l - q;
      if (t < 1 / 6) return p + (q - p) * 6 * t;
      if (t < 1 / 2) return q;
      if (t < 2 / 3) return p + (q - p) * (2 / 3 - t) * 6;
      return p;
    };
    const hx = v => Math.round(v * 255).toString(16).padStart(2, '0');
    return '#' + hx(f(h + 1 / 3)) + hx(f(h)) + hx(f(h - 1 / 3));
  }
  // 5-step ramp: shadows cooler & more saturated, highlights warmer & lighter
  const rampCache = new Map();
  function ramp(base) {
    if (rampCache.has(base)) return rampCache.get(base);
    const [h, s, l] = hexToHsl(base);
    const toward = (target, k) => h + ((((target - h) % 360) + 540) % 360 - 180) * k;
    const r = [
      hslToHex(toward(240, 0.25), s * 1.1 + 0.06, l * 0.3),
      hslToHex(toward(240, 0.12), s * 1.04 + 0.03, l * 0.6),
      base,
      hslToHex(toward(55, 0.08), s * 0.9, l + (1 - l) * 0.42),
      hslToHex(toward(55, 0.14), s * 0.65, l + (1 - l) * 0.78),
    ];
    rampCache.set(base, r);
    return r;
  }

  const OUTLINE = '#0c0f22';

  /* rows: array of strings (material chars, '.' transparent, 'K' outline)
   * mats: char → { c: base, g: group, glow: bool, tone: offset }
   * Returns { w, h, data: Uint8ClampedArray RGBA } padded by 1px for the outline. */
  function shadeRows(rows, mats, outline = OUTLINE) {
    const H = rows.length, W = Math.max(...rows.map(r => r.length));
    const at = (x, y) => (y < 0 || y >= H || x < 0 || x >= W) ? '.' : (rows[y][x] || '.');
    const solid = ch => ch !== '.' && ch !== ' ';
    const group = ch => (mats[ch] && mats[ch].g) || ch;
    const parts = rows.parts;
    const partAt = (x, y) => (parts && y >= 0 && y < H && x >= 0 && x < W ? parts[y][x] : -1);
    const w = W + 2, h = H + 2;
    const data = new Uint8ClampedArray(w * h * 4);
    const put = (x, y, hex) => { const i = ((y + 1) * w + (x + 1)) * 4; const [r, g, b] = hexToRgb(hex); data[i] = r; data[i + 1] = g; data[i + 2] = b; data[i + 3] = 255; };
    const N4 = [[1, 0], [-1, 0], [0, 1], [0, -1]];
    for (let y = -1; y <= H; y++) {
      for (let x = -1; x <= W; x++) {
        const ch = at(x, y);
        if (!solid(ch)) {
          if (N4.some(([dx, dy]) => { const n = at(x + dx, y + dy); return solid(n) && n !== 'K'; })) put(x, y, outline);
          continue;
        }
        if (ch === 'K') {
          const nb = N4.map(([dx, dy]) => at(x + dx, y + dy));
          const inside = nb.every(solid);
          const mat = nb.map(n => mats[n]).find(m => m && !m.glow);
          put(x, y, inside && mat && outline === OUTLINE ? ramp(mat.c)[0] : outline);
          continue;
        }
        const m = mats[ch];
        if (!m) continue;
        if (m.glow) { put(x, y, m.c); continue; }
        const gr = group(ch);
        const pt = partAt(x, y);
        // an edge = different material group, or (same group) a different shape part
        const differsAt = (nx, ny) => { const n = at(nx, ny); return !solid(n) || n === 'K' || group(n) !== gr || (parts && partAt(nx, ny) !== pt && !(mats[n] && mats[n].glow)); };
        let tone = 2 + (m.tone || 0);
        const up = differsAt(x, y - 1), left = differsAt(x - 1, y);
        if (up) tone += 1;
        if (left) tone += 0.6;
        if (up && left) tone += 0.6; // specular corner
        if (differsAt(x, y + 1)) tone -= 1;
        if (differsAt(x + 1, y)) tone -= 0.6;
        // contact shadow: a part drawn in front (higher index) right next to this pixel
        if (parts) for (const [dx, dy] of N4) { const q = partAt(x + dx, y + dy); if (q > pt && solid(at(x + dx, y + dy)) && !(mats[at(x + dx, y + dy)] || {}).glow) { tone -= 0.9; break; } }
        // ambient occlusion: two pixels below is another (front) part
        if (solid(at(x, y + 2)) && group(at(x, y + 2)) !== gr && !differsAt(x, y + 1)) tone -= 0.4;
        tone += (0.5 - y / H) * 0.5;
        put(x, y, ramp(m.c)[Math.max(0, Math.min(4, Math.round(tone)))]);
      }
    }
    // Internal edges between different non-glow materials → darker seam (selective outline)
    return { w, h, data };
  }

  /* ---------------- shape rasterizer ----------------
   * shapes (drawn in order, later wins):
   *   ['e', mat, cx, cy, rx, ry]          ellipse
   *   ['r', mat, x0, y0, x1, y1]          rect (inclusive)
   *   ['p', mat, [[x,y], ...]]            polygon
   *   ['l', mat, x0, y0, x1, y1, width]   thick line (capsule)
   *   ['k', ...same as l]                 an explicit outline seam (material 'K') */
  function rasterize(W, H, shapes) {
    const grid = Array.from({ length: H }, () => Array(W).fill('.'));
    const parts = Array.from({ length: H }, () => Array(W).fill(-1));
    const inPoly = (pts, x, y) => {
      let c = false;
      for (let i = 0, j = pts.length - 1; i < pts.length; j = i++) {
        const [xi, yi] = pts[i], [xj, yj] = pts[j];
        if ((yi > y) !== (yj > y) && x < (xj - xi) * (y - yi) / (yj - yi) + xi) c = !c;
      }
      return c;
    };
    const distSeg = (px, py, x0, y0, x1, y1) => {
      const dx = x1 - x0, dy = y1 - y0;
      const t = Math.max(0, Math.min(1, ((px - x0) * dx + (py - y0) * dy) / (dx * dx + dy * dy || 1)));
      return Math.hypot(px - (x0 + t * dx), py - (y0 + t * dy));
    };
    for (let si = 0; si < shapes.length; si++) {
      const s = shapes[si];
      const [t, m] = s;
      const mat = t === 'k' ? 'K' : m;
      for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) {
        const px = x + 0.5, py = y + 0.5;
        let hit = false;
        if (t === 'e') hit = ((px - s[2]) / s[4]) ** 2 + ((py - s[3]) / s[5]) ** 2 <= 1;
        else if (t === 'r') hit = x >= s[2] && x <= s[4] && y >= s[3] && y <= s[5];
        else if (t === 'p') hit = inPoly(s[2], px, py);
        else if (t === 'l' || t === 'k') hit = distSeg(px, py, s[2], s[3], s[4], s[5]) <= (s[6] || 1) / 2;
        if (hit) { grid[y][x] = mat; parts[y][x] = si; }
      }
    }
    const rows = grid.map(r => r.join(''));
    rows.parts = parts; // shape index per pixel → per-part bevel and contact shadows in shadeRows
    return rows;
  }

  /* ---------------- lit pixel shading ----------------
   * Hand-shaded look from shapes: each part is rasterized at k× resolution, given a height field
   * (domes for ellipses / limbs, bevelled plates for polygons / rects), lit from the top-left, and
   * reduced to the material's 5-tone ramp at 1×. Adds specular pixels on shiny materials (mat.spec),
   * dark seams where a part sits behind another, and the outer outline. Same output as shadeRows. */
  const LV = (() => { const v = [-0.55, -0.75, 0.62], n = Math.hypot(...v); return v.map(x => x / n); })();
  const HV = (() => { const v = [LV[0], LV[1], LV[2] + 1], n = Math.hypot(...v); return v.map(x => x / n); })();
  function scaleShape(s, k) {
    const [t, m] = s;
    if (t === 'e') return [t, m, s[2] * k, s[3] * k, s[4] * k, s[5] * k];
    if (t === 'r') return [t, m, s[2] * k, s[3] * k, (s[4] + 1) * k - 1, (s[5] + 1) * k - 1];
    if (t === 'p') return [t, m, s[2].map(([x, y]) => [x * k, y * k])];
    return [t, m, (s[2] + 0.5) * k, (s[3] + 0.5) * k, (s[4] + 0.5) * k, (s[5] + 0.5) * k, (s[6] || 1) * k];
  }
  function shadeLit(W, H, shapes, mats, outline = OUTLINE, k = 4) {
    const HW = W * k, HH = H * k;
    const hi = rasterize(HW, HH, shapes.map(s => scaleShape(s, k)));
    const P = hi.parts;
    const solidCh = ch => ch !== '.' && ch !== ' ';
    // distance to the edge of the own shape (chamfer)
    const D = new Float32Array(HW * HH);
    for (let y = 0; y < HH; y++) for (let x = 0; x < HW; x++) D[y * HW + x] = solidCh(hi[y][x]) ? 1e6 : 0;
    const dv = (x, y, p) => (x < 0 || y < 0 || x >= HW || y >= HH || P[y][x] !== p ? 0 : D[y * HW + x]);
    for (let y = 0; y < HH; y++) for (let x = 0; x < HW; x++) {
      const i = y * HW + x; if (!D[i]) continue; const p = P[y][x];
      D[i] = Math.min(D[i], dv(x - 1, y, p) + 1, dv(x, y - 1, p) + 1, dv(x - 1, y - 1, p) + 1.41, dv(x + 1, y - 1, p) + 1.41);
    }
    const maxD = new Float32Array(shapes.length);
    for (let y = HH - 1; y >= 0; y--) for (let x = HW - 1; x >= 0; x--) {
      const i = y * HW + x; if (!D[i]) continue; const p = P[y][x];
      D[i] = Math.min(D[i], dv(x + 1, y, p) + 1, dv(x, y + 1, p) + 1, dv(x + 1, y + 1, p) + 1.41, dv(x - 1, y + 1, p) + 1.41);
      if (D[i] > maxD[p]) maxD[p] = D[i];
    }
    const Hf = new Float32Array(HW * HH);
    for (let i = 0; i < HW * HH; i++) {
      if (!D[i]) continue;
      const p = P[Math.floor(i / HW)][i % HW], t = shapes[p][0];
      const round = t === 'e' || t === 'l';
      const R = Math.max(1, round ? maxD[p] : Math.min(maxD[p], 2.4 * k));
      const q = Math.min(D[i] / R, 1);
      Hf[i] = R * Math.sqrt(1 - (1 - q) * (1 - q)) * (round ? 1 : 0.85);
    }
    const hAt = (x, y, p, own) => (x < 0 || y < 0 || x >= HW || y >= HH || P[y][x] !== p ? own : Hf[y * HW + x]);
    // light every hi-res pixel, then reduce k×k blocks (majority material / part, mean light)
    const lo = Array.from({ length: H }, () => Array(W).fill(null));
    for (let Y = 0; Y < H; Y++) for (let X = 0; X < W; X++) {
      const cnt = new Map();
      for (let yy = 0; yy < k; yy++) for (let xx = 0; xx < k; xx++) {
        const x = X * k + xx, y = Y * k + yy, ch = hi[y][x];
        if (!solidCh(ch)) continue;
        const p = P[y][x], own = Hf[y * HW + x];
        let nx = -(hAt(x + 1, y, p, own) - hAt(x - 1, y, p, own)) / 2, ny = -(hAt(x, y + 1, p, own) - hAt(x, y - 1, p, own)) / 2, nz = 1;
        const nl = Math.hypot(nx, ny, nz); nx /= nl; ny /= nl; nz /= nl;
        const dif = Math.max(0, nx * LV[0] + ny * LV[1] + nz * LV[2]);
        const sp = Math.pow(Math.max(0, nx * HV[0] + ny * HV[1] + nz * HV[2]), 24);
        const key = ch + '|' + p;
        const c = cnt.get(key) || { ch, p, n: 0, dif: 0, sp: 0 };
        c.n++; c.dif += dif; c.sp = Math.max(c.sp, sp);
        cnt.set(key, c);
      }
      let best = null, tot = 0;
      for (const c of cnt.values()) { tot += c.n; if (!best || c.n > best.n || (c.n === best.n && c.p > best.p)) best = c; }
      if (best && tot >= k * k * 0.45) lo[Y][X] = { ch: best.ch, p: best.p, dif: best.dif / best.n, sp: best.sp };
    }
    const w = W + 2, h = H + 2, data = new Uint8ClampedArray(w * h * 4);
    const put = (x, y, hex) => { const i = ((y + 1) * w + (x + 1)) * 4; const n = parseInt(hex.slice(1), 16); data[i] = n >> 16; data[i + 1] = (n >> 8) & 255; data[i + 2] = n & 255; data[i + 3] = 255; };
    const at = (x, y) => (x < 0 || y < 0 || x >= W || y >= H ? null : lo[y][x]);
    const group = ch => (mats[ch] && mats[ch].g) || ch;
    const N4 = [[1, 0], [-1, 0], [0, 1], [0, -1]];
    for (let y = -1; y <= H; y++) for (let x = -1; x <= W; x++) {
      const c = at(x, y);
      if (!c) { if (N4.some(([dx, dy]) => { const n = at(x + dx, y + dy); return n && n.ch !== 'K'; })) put(x, y, outline); continue; }
      if (c.ch === 'K') {
        const nb = N4.map(([dx, dy]) => at(x + dx, y + dy));
        const mat = nb.map(n => n && mats[n.ch]).find(m => m && !m.glow);
        put(x, y, nb.every(Boolean) && mat && outline === OUTLINE ? ramp(mat.c)[0] : outline);
        continue;
      }
      const m = mats[c.ch];
      if (!m) continue;
      if (m.glow) { put(x, y, m.c); continue; }
      const rp = ramp(m.c);
      let tone = -0.15 + c.dif * 5.0 + (0.5 - y / H) * 0.5;
      // a part in front (later shape) right next to this pixel: seam / contact shadow
      for (const [dx, dy] of N4) {
        const n = at(x + dx, y + dy);
        if (!n || n.p <= c.p || (mats[n.ch] || {}).glow) continue;
        tone = group(n.ch) !== group(c.ch) ? Math.min(tone, 0.6) : tone - 1.1;
        break;
      }
      const ti = Math.max(0, Math.min(4, Math.round(tone)));
      if ((m.spec || 0) > 0 && c.sp * m.spec > 0.42 && ti >= 3) put(x, y, shadeHex(rp[4], 70));
      else put(x, y, rp[ti]);
    }
    return { w, h, data };
  }

  /* ---------------- guardians (64x64, facing right; ground at y≈62) ----------------
   * Built from PARTS so they can be animated (rotated around a joint) and re-skinned per
   * armor slot later (set bonuses). Each part:
   *   id, slot (head / chest / arms / legs / cls), pivot [x, y] (joint, sprite coords),
   *   body: true → moves with the torso (lean / breathing), follow: id → uses that part's pose,
   *   shapes (see rasterize). Parts are listed back to front.
   * Materials: W main armor, R red/accent, N dark armor/hood/coat, U undersuit, G gold/light trim,
   * B secondary accent (blue/grey), C cloth (cape/mark), c cloth shade, S steel, V visor/eyes (glow), E emblem (glow) */
  const GUARDIANS = {
    // Titan: a broad, planted wedge — small helm, huge pauldrons, legs braced apart.
    titan: {
      pal: { W: '#dfe4ee', R: '#c8323c', N: '#39435a', U: '#222836', G: '#d8a830', B: '#93a2ba', C: '#a82834', S: '#c3ccdc' },
      hand: [56, 41], hip: [32, 39],
      parts: [
        { id: 'farArm', slot: 'arms', pivot: [19, 24], body: true, shapes: [
          ['p', 'U', [[16, 25], [22, 26], [19, 36], [14, 35]]],
          ['p', 'W', [[13, 34], [20, 35], [19, 42], [12, 41]]],
          ['e', 'U', 14, 42, 3, 3],
          ['e', 'W', 19, 23, 7, 5.5], ['p', 'R', [[13, 21], [25, 20], [24, 24], [14, 25]]],
          ['l', 'B', 14, 27, 24, 26, 1]] },
        { id: 'farLeg', slot: 'legs', pivot: [26, 38], shapes: [
          ['p', 'U', [[23, 38], [30, 38], [27, 50], [21, 50]]],
          ['p', 'W', [[21, 42], [29, 41], [27, 50], [20, 50]]],
          ['p', 'W', [[20, 50], [27, 50], [26, 59], [18, 59]]],
          ['e', 'R', 24, 50, 3, 2.6], ['l', 'B', 20, 55, 26, 55, 1],
          ['p', 'N', [[17, 58], [27, 58], [28, 62], [14, 62]]]] },
        { id: 'nearLeg', slot: 'legs', pivot: [37, 38], shapes: [
          ['p', 'U', [[33, 38], [41, 38], [44, 50], [36, 50]]],
          ['p', 'W', [[34, 41], [42, 41], [44, 50], [36, 50]]],
          ['p', 'W', [[36, 50], [44, 50], [46, 59], [37, 59]]],
          ['e', 'R', 40, 50, 3.2, 2.8], ['l', 'B', 37, 55, 45, 55, 1],
          ['p', 'N', [[36, 58], [47, 58], [50, 62], [35, 62]]]] },
        { id: 'torso', slot: 'chest', pivot: [32, 39], body: true, shapes: [
          ['p', 'U', [[25, 34], [39, 34], [38, 41], [26, 41]]],
          ['p', 'W', [[20, 21], [43, 20], [46, 28], [41, 36], [23, 36], [18, 28]]],
          ['p', 'S', [[22, 22], [31, 22], [31, 30], [24, 32], [20, 27]]],
          ['p', 'W', [[33, 22], [42, 22], [44, 28], [40, 32], [33, 30]]],
          ['p', 'R', [[27, 24], [37, 24], [32, 30]]], ['r', 'E', 31, 25, 33, 27],
          ['l', 'B', 23, 33, 41, 33, 1.2],
          ['p', 'N', [[24, 37], [40, 37], [39, 41], [25, 41]]], ['r', 'G', 30, 37, 34, 40]] },
        { id: 'mark', slot: 'cls', pivot: [32, 39], body: true, shapes: [
          ['p', 'C', [[29, 40], [36, 40], [37, 51], [32, 55], [28, 51]]],
          ['l', 'G', 29, 41, 36, 41, 1], ['l', 'c', 32, 42, 32, 52, 1]] },
        { id: 'head', slot: 'head', pivot: [32, 18], body: true, shapes: [
          ['r', 'U', 29, 16, 36, 21],
          ['e', 'N', 32, 12, 8.5, 7.5],
          ['p', 'W', [[28, 7], [38, 7], [41, 12], [39, 18], [32, 20], [27, 17]]],
          ['p', 'S', [[28, 7], [33, 6], [34, 12], [29, 14]]],
          ['r', 'B', 30, 5, 33, 9],
          ['l', 'S', 34, 11, 39, 11, 1], ['l', 'V', 33, 13, 40, 13, 1.8],
          ['p', 'N', [[33, 16], [39, 16], [38, 19], [33, 19]]]] },
        { id: 'nearArm', slot: 'arms', pivot: [43, 24], body: true, shapes: [
          ['p', 'U', [[42, 26], [48, 27], [51, 35], [45, 36]]],
          ['p', 'W', [[47, 33], [54, 34], [56, 41], [49, 42]]],
          ['l', 'R', 51, 34, 52, 41, 1.2],
          ['e', 'U', 57, 39, 3, 3],
          ['e', 'W', 44, 23, 9, 6.5],
          ['p', 'R', [[38, 20], [50, 19], [51, 22], [39, 23]]],
          ['l', 'B', 37, 27, 52, 26, 1.2]] },
      ],
    },
    // Hunter: slim and forward-leaning — hood, flowing cloak, one leg reaching ahead.
    hunter: {
      pal: { W: '#aeb9cb', R: '#c8323c', N: '#202a40', U: '#161b28', G: '#c9ced8', B: '#3aa6ee', C: '#2a3858', L: '#6a5038' },
      hand: [55, 40], hip: [32, 39],
      parts: [
        { id: 'cloak', slot: 'cls', pivot: [24, 22], body: true, shapes: [
          ['p', 'C', [[23, 18], [34, 20], [31, 40], [22, 62], [6, 61], [12, 36], [16, 24]]],
          ['p', 'B', [[18, 26], [22, 27], [18, 48], [12, 58], [15, 38]]],
          ['l', 'c', 24, 28, 20, 58, 1], ['l', 'c', 28, 28, 25, 52, 1]] },
        { id: 'farArm', slot: 'arms', pivot: [21, 25], body: true, shapes: [
          ['p', 'U', [[19, 25], [24, 26], [20, 37], [16, 36]]],
          ['p', 'W', [[15, 35], [20, 36], [19, 41], [14, 40]]],
          ['e', 'U', 15, 41, 2.6, 2.6],
          ['e', 'W', 22, 24, 5, 4], ['l', 'B', 18, 27, 26, 26, 1]] },
        { id: 'farLeg', slot: 'legs', pivot: [26, 38], shapes: [
          ['p', 'U', [[24, 38], [31, 38], [27, 50], [21, 50]]],
          ['p', 'W', [[22, 43], [29, 42], [27, 50], [21, 50]]],
          ['p', 'W', [[21, 50], [27, 50], [25, 59], [19, 59]]],
          ['e', 'U', 24, 50, 2.6, 2.2],
          ['p', 'N', [[18, 58], [26, 58], [27, 62], [15, 62]]]] },
        { id: 'nearLeg', slot: 'legs', pivot: [37, 38], shapes: [
          ['p', 'U', [[32, 38], [39, 38], [43, 49], [36, 50]]],
          ['p', 'W', [[33, 42], [40, 42], [43, 49], [36, 50]]],
          ['p', 'W', [[36, 50], [43, 49], [46, 59], [38, 59]]],
          ['e', 'U', 40, 50, 2.8, 2.4], ['l', 'B', 38, 55, 45, 54, 1],
          ['p', 'N', [[37, 58], [47, 58], [50, 62], [36, 62]]]] },
        { id: 'torso', slot: 'chest', pivot: [32, 39], body: true, shapes: [
          ['p', 'U', [[26, 34], [38, 34], [37, 41], [27, 41]]],
          ['p', 'N', [[24, 20], [40, 20], [42, 30], [38, 37], [26, 37], [22, 29]]],
          ['p', 'U', [[27, 22], [38, 22], [39, 30], [33, 34], [27, 31]]],
          ['l', 'B', 26, 25, 39, 31, 2], ['l', 'G', 27, 29, 38, 34, 1],
          ['e', 'C', 32, 20, 8, 3.4], ['l', 'B', 25, 21, 39, 21, 1.2],
          ['p', 'L', [[25, 36], [39, 36], [38, 40], [26, 40]]], ['r', 'G', 30, 36, 34, 39],
          ['p', 'L', [[36, 39], [40, 39], [40, 44], [36, 44]]]] },
        { id: 'head', slot: 'head', pivot: [33, 19], body: true, shapes: [
          ['r', 'U', 29, 17, 35, 21],
          ['p', 'N', [[24, 18], [25, 9], [32, 4], [39, 8], [41, 17], [37, 21], [28, 21]]],
          ['p', 'C', [[25, 17], [26, 9], [31, 6], [30, 18]]],
          ['e', 'U', 35, 14, 4.8, 4.6],
          ['l', 'B', 27, 8, 25, 17, 1.2],
          ['l', 'V', 33.5, 13.5, 35.5, 13.5, 1.8], ['l', 'V', 37.5, 13.5, 39.5, 13.5, 1.8]] },
        { id: 'nearArm', slot: 'arms', pivot: [41, 25], body: true, shapes: [
          ['p', 'U', [[40, 26], [45, 27], [49, 34], [44, 36]]],
          ['p', 'W', [[47, 32], [54, 33], [55, 40], [48, 41]]],
          ['l', 'B', 50, 33, 51, 40, 1],
          ['e', 'U', 56, 38, 2.8, 2.8],
          ['e', 'W', 41, 23, 6, 4.6], ['p', 'B', [[36, 21], [46, 20], [47, 24], [37, 25]]]] },
      ],
    },
    // Warlock: tall and vertical — long coat panels, slim helm, bond on the far arm.
    warlock: {
      pal: { W: '#eaa92e', R: '#c8323c', N: '#1d1d2a', U: '#282838', G: '#ffe38f', B: '#2f7ae2', C: '#22222f', L: '#7a5a30' },
      hand: [53, 39], hip: [32, 40],
      parts: [
        { id: 'coatTails', slot: 'chest', pivot: [32, 38], body: true, shapes: [
          ['p', 'N', [[24, 36], [31, 37], [29, 62], [16, 62], [20, 44]]],
          ['p', 'N', [[34, 37], [41, 36], [48, 62], [35, 62]]],
          ['l', 'B', 21, 44, 17, 61, 1.2], ['l', 'B', 43, 44, 47, 61, 1.2],
          ['l', 'G', 18, 60, 28, 60, 1], ['l', 'G', 37, 60, 46, 60, 1]] },
        { id: 'boots', slot: 'legs', pivot: [32, 40], shapes: [
          ['p', 'U', [[26, 40], [31, 40], [29, 54], [25, 54]]],
          ['p', 'U', [[34, 40], [39, 40], [41, 54], [36, 54]]],
          ['p', 'N', [[24, 53], [30, 53], [29, 60], [23, 60]]],
          ['p', 'N', [[35, 53], [42, 53], [44, 60], [36, 60]]],
          ['p', 'U', [[22, 59], [30, 59], [31, 62], [20, 62]]],
          ['p', 'U', [[35, 59], [44, 59], [47, 62], [34, 62]]]] },
        { id: 'farArm', slot: 'arms', pivot: [21, 25], body: true, shapes: [
          ['p', 'N', [[19, 25], [24, 26], [20, 37], [16, 36]]],
          ['p', 'U', [[15, 35], [20, 36], [19, 41], [14, 40]]],
          ['e', 'U', 15, 41, 2.6, 2.6]] },
        { id: 'bond', slot: 'cls', pivot: [21, 25], body: true, follow: 'farArm', shapes: [
          ['p', 'E', [[15, 34], [21, 35], [20, 38], [14, 37]]],
          ['e', 'G', 17, 33, 1.8, 1.8]] },
        { id: 'torso', slot: 'chest', pivot: [32, 40], body: true, shapes: [
          ['p', 'N', [[24, 20], [40, 20], [42, 32], [39, 44], [25, 44], [22, 32]]],
          ['p', 'U', [[28, 22], [37, 22], [38, 36], [32, 42], [27, 36]]],
          ['l', 'G', 26, 23, 32, 31, 1.4], ['l', 'G', 39, 23, 33, 31, 1.4],
          ['e', 'E', 32, 29, 1.8, 1.8],
          ['l', 'B', 29, 34, 28, 43, 1], ['l', 'B', 36, 34, 37, 43, 1],
          ['p', 'G', [[25, 38], [40, 38], [39, 41], [26, 41]]],
          ['p', 'N', [[26, 41], [39, 41], [41, 52], [32, 56], [24, 52]]],
          ['l', 'G', 32, 42, 32, 54, 1.4]] },
        { id: 'head', slot: 'head', pivot: [32, 19], body: true, shapes: [
          ['r', 'U', 29, 17, 35, 21],
          ['p', 'W', [[27, 19], [28, 10], [31, 3], [36, 7], [39, 16], [37, 20], [29, 20]]],
          ['p', 'G', [[30, 5], [33, 4], [34, 12], [30, 14]]],
          ['e', 'N', 35, 15, 4.6, 4.4],
          ['l', 'G', 33, 12, 38, 12, 1], ['l', 'V', 33, 14, 38, 14, 1.8],
          ['l', 'G', 28, 10, 27, 18, 1]] },
        { id: 'farShoulder', slot: 'arms', pivot: [21, 25], body: true, follow: 'farArm', shapes: [
          ['e', 'W', 22, 23, 5, 3.8], ['l', 'G', 17, 25, 27, 24, 1]] },
        { id: 'nearArm', slot: 'arms', pivot: [42, 25], body: true, shapes: [
          ['p', 'N', [[41, 26], [46, 27], [50, 34], [45, 36]]],
          ['p', 'W', [[48, 32], [54, 33], [55, 39], [49, 40]]],
          ['l', 'G', 51, 33, 52, 39, 1],
          ['e', 'U', 56, 37, 2.8, 2.8],
          ['e', 'W', 42, 23, 6, 4.2], ['l', 'G', 36, 21, 48, 20, 1.2]] },
      ],
    },
  };
  const CLASS_KEYS = ['titan', 'hunter', 'warlock'];
  const ARMOR_PART_SLOTS = ['head', 'chest', 'arms', 'legs', 'cls'];
  /* Proportion pass (spyKles-leaning): the part shapes above are authored on a stocky
   * template; each part is slimmed / stretched around its joint before shading so the
   * figure reads ~4.5 heads tall with a tight silhouette — small head, long torso and
   * legs, shoulders pulled in (warlock most of all, so the coat's vertical line leads),
   * hunter leaning forward with the cloak flowing back, titan an inverted wedge.
   * [cx, cy, sx, sy, dx, dy, shear] — shear leans the part (x += shear * (y - cy)).
   * Decor / motif shapes go through the same transform as their part, so armor
   * variants and theme motifs shrink with the part they sit on. Pivots, hand and hip
   * in GUARDIANS are already in transformed coordinates. */
  const PART_XFORM = {
    titan: {
      farArm: [20, 23, 0.88, 1.08, -1.5, 1, 0], farLeg: [27, 62, 0.86, 1.07, -1, 0, 0],
      nearLeg: [36, 62, 0.86, 1.07, 1, 0, 0], torso: [32, 30, 0.9, 1.12, 0, 0.5, -0.02],
      mark: [32, 40, 0.82, 1.12, 0, 0, 0], head: [32, 13, 0.78, 0.8, 0, 1, -0.03],
      nearArm: [43, 23, 0.94, 1.08, 0, 1, 0],
    },
    hunter: {
      cloak: [24, 40, 1.1, 1.04, -1.5, 0, -0.05], farArm: [22, 24, 0.86, 1.1, -1.5, 1, 0],
      farLeg: [28, 62, 0.84, 1.08, -2, 0, 0], nearLeg: [35, 62, 0.84, 1.08, 2, 0, 0],
      torso: [32, 30, 0.84, 1.14, 0, 0.5, -0.07], head: [32, 13, 0.8, 0.84, 1, 1, -0.05],
      nearArm: [41, 24, 0.9, 1.1, 0, 1, 0],
    },
    warlock: {
      coatTails: [32, 56, 0.88, 1.05, 0, 0, 0], boots: [32, 62, 0.86, 1.08, 0, 0, 0],
      farArm: [22, 24, 0.84, 1.1, -1.5, 1, 0], bond: [22, 24, 0.84, 1.1, -1.5, 1, 0],
      torso: [32, 32, 0.86, 1.12, 0, 0.5, -0.02], head: [32, 13, 0.76, 0.88, 0, 0.5, -0.02],
      farShoulder: [22, 24, 0.72, 1.02, -1, 1, 0], nearArm: [42, 24, 0.78, 1.08, 0, 1, 0],
    },
  };
  function xformShapes(key, partId, shapes) {
    const xf = PART_XFORM[key] && PART_XFORM[key][partId];
    if (!xf) return shapes;
    const [cx, cy, sx, sy, dx, dy, shear] = xf;
    const px = (x, y) => cx + (x - cx) * sx + shear * (y - cy) + dx;
    const py = y => cy + (y - cy) * sy + dy;
    return shapes.map(s => {
      const [t, m] = s;
      if (t === 'e') return [t, m, px(s[2], s[3]), py(s[3]), s[4] * sx, s[5] * sy];
      if (t === 'r') {
        const xs = [px(s[2], s[3]), px(s[4], s[5])], ys = [py(s[3]), py(s[5])];
        return [t, m, Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)];
      }
      if (t === 'p') return [t, m, s[2].map(([x, y]) => [px(x, y), py(y)])];
      return [t, m, px(s[2], s[3]), py(s[3]), px(s[4], s[5]), py(s[5]), (s[6] || 1) * (sx + sy) / 2];
    });
  }
  function guardianMats(key, elementColor, override) {
    const p = { ...GUARDIANS[key].pal, ...(override || {}) };
    const m = { V: { c: shadeHex(elementColor, 50), glow: true }, E: { c: elementColor, glow: true }, c: { c: shadeHex(p.C, -30), g: 'C' } };
    for (const k of ['W', 'R', 'N', 'U', 'G', 'B', 'C', 'L', 'S']) if (p[k]) m[k] = { c: p[k] };
    // X = per-piece accent color from the armor icon, Y = its glowing version (decor / motifs)
    m.X = { c: p.X || p.G || '#d8a830' };
    m.Y = { c: p.Y || elementColor, glow: true };
    // shiny armor plates / trim get specular pixels; cloth and undersuit stay matte
    for (const k of ['W', 'G', 'S', 'B', 'R', 'X']) if (m[k]) m[k].spec = k === 'G' || k === 'S' || k === 'X' ? 1 : 0.8;
    return m;
  }
  const partCache = new Map();
  function partRows(key, id) {
    const ck = key + ':' + id;
    if (!partCache.has(ck)) partCache.set(ck, rasterize(64, 64, xformShapes(key, id, GUARDIANS[key].parts.find(p => p.id === id).shapes)));
    return partCache.get(ck);
  }
  /* ---- per-piece shape variants ----
   * slotLook: { head: { seed, exotic }, arms: {...}, ... } — seed is the armor piece's name/hash.
   * The seed hashes (deterministically) to one decor variant per slot, layered onto the base part
   * shapes, so every armor piece gets its own silhouette and the same piece always looks the same.
   * Exotics (exotic: true) get an extra glowing accent on top. No seed → plain base part. */
  function armorHash(seed) {
    let h = 2166136261;
    const s = String(seed);
    for (let i = 0; i < s.length; i++) { h ^= s.charCodeAt(i); h = Math.imul(h, 16777619); }
    return h >>> 0;
  }
  // Decor shape sets per part id. Coordinates follow the base parts above (64px, facing right).
  const PART_DECOR = {
    head: [
      // small crest fin
      [['p', 'R', [[29, 7], [32, 1], [35, 7], [33, 8], [31, 8]]]],
      // short horns
      [['p', 'G', [[26, 8], [20, 3], [22, 11]]], ['p', 'G', [[38, 8], [44, 3], [42, 11]]]],
      // antenna + brow band
      [['l', 'B', 28, 6, 24, 0, 1.2], ['e', 'E', 23, 0, 1.6, 1.6], ['r', 'G', 30, 10, 40, 11]],
      // mohawk spikes
      [['p', 'R', [[27, 7], [29, 1], [31, 6]]], ['p', 'R', [[31, 6], [34, 0], [36, 6]]]],
      // side fins / ear guards
      [['p', 'B', [[25, 11], [19, 14], [24, 17]]], ['p', 'B', [[39, 11], [45, 14], [40, 17]]]],
    ],
    torso: [
      // emblem diamond
      [['p', 'G', [[32, 25], [35, 29], [32, 33], [29, 29]]], ['e', 'E', 32, 29, 1.5, 1.8]],
      // plate lines
      [['l', 'G', 26, 27, 39, 27, 1.2], ['l', 'B', 26, 31, 39, 31, 1.2]],
      // high collar
      [['p', 'R', [[25, 23], [28, 18], [32, 21], [36, 18], [40, 23], [36, 24], [32, 23], [28, 24]]]],
      // diagonal sash
      [['l', 'R', 27, 24, 39, 34, 2.6], ['l', 'G', 27, 26, 37, 34, 1]],
      // chevron
      [['p', 'B', [[27, 26], [32, 30], [38, 26], [38, 28], [32, 32], [27, 28]]]],
    ],
    coatTails: [
      [['l', 'G', 19, 57, 27, 57, 1.2], ['l', 'G', 38, 57, 45, 57, 1.2]],
      [['p', 'B', [[18, 61], [22, 54], [26, 61]]], ['p', 'B', [[38, 61], [42, 54], [46, 61]]]],
      [['l', 'R', 19, 59, 26, 52, 1.2], ['l', 'R', 45, 59, 38, 52, 1.2]],
    ],
    nearArm: [
      // larger pauldron rim
      [['e', 'W', 43, 22, 8.5, 6], ['l', 'G', 36, 25, 51, 24, 1.2]],
      // shoulder spikes
      [['p', 'G', [[38, 20], [36, 13], [43, 18]]], ['p', 'G', [[45, 19], [47, 12], [50, 19]]]],
      // gauntlet bands
      [['l', 'G', 50, 33, 51, 40, 1.4], ['l', 'R', 53, 33, 54, 40, 1.4]],
      // arm fin
      [['p', 'B', [[40, 19], [50, 14], [47, 22]]]],
    ],
    farArm: [
      [['e', 'W', 20, 22, 6.5, 5], ['l', 'G', 15, 25, 25, 24, 1]],
      [['p', 'G', [[17, 21], [14, 14], [21, 19]]]],
      [['l', 'R', 15, 31, 20, 32, 1.4], ['l', 'G', 14, 35, 19, 36, 1.4]],
      [['p', 'B', [[23, 20], [29, 15], [26, 23]]]],
    ],
    farShoulder: [
      [['e', 'W', 22, 22, 7, 5.4], ['l', 'G', 16, 24, 28, 23, 1]],
      [['p', 'G', [[19, 21], [16, 14], [23, 19]]]],
      [['l', 'R', 17, 22, 27, 21, 1.4]],
      [['p', 'B', [[26, 20], [32, 15], [29, 23]]]],
    ],
    nearLeg: [
      // knee guard
      [['e', 'G', 40, 50, 4, 3.4], ['e', 'E', 40, 50, 1.4, 1.4]],
      // shin spike
      [['p', 'B', [[44, 53], [50, 55], [44, 57]]]],
      // boot cuff
      [['l', 'R', 37, 57, 46, 57, 1.8], ['l', 'G', 40, 52, 41, 58, 1.2]],
      // plate lines
      [['l', 'B', 36, 46, 43, 46, 1.2], ['l', 'B', 38, 54, 45, 54, 1.2]],
    ],
    farLeg: [
      [['e', 'G', 24, 50, 3.8, 3.2], ['e', 'E', 24, 50, 1.3, 1.3]],
      [['p', 'B', [[20, 53], [14, 55], [20, 57]]]],
      [['l', 'R', 19, 57, 27, 57, 1.8], ['l', 'G', 23, 52, 23, 58, 1.2]],
      [['l', 'B', 22, 46, 28, 46, 1.2], ['l', 'B', 20, 54, 26, 54, 1.2]],
    ],
    boots: [
      [['p', 'W', [[25, 54], [26, 44], [30, 44], [30, 54]]], ['p', 'W', [[35, 54], [35, 44], [39, 44], [41, 54]]], ['l', 'G', 24, 56, 42, 56, 1.2]],
      [['p', 'B', [[25, 54], [27, 46], [30, 46], [30, 54]]], ['p', 'B', [[35, 54], [35, 46], [38, 46], [41, 54]]], ['e', 'E', 32, 50, 1.6, 1.6]],
      [['l', 'R', 27, 45, 27, 58, 1.4], ['l', 'R', 38, 45, 39, 58, 1.4]],
      [['p', 'G', [[24, 56], [26, 48], [32, 52], [38, 48], [42, 56]]]],
    ],
    mark: [
      [['p', 'G', [[32, 42], [34, 46], [32, 50], [30, 46]]], ['e', 'E', 32, 46, 1.2, 1.2]],
      [['l', 'G', 30, 44, 35, 44, 1.2], ['l', 'G', 30, 47, 35, 47, 1.2]],
      [['p', 'B', [[29, 50], [32, 44], [35, 50], [32, 48]]]],
      [['l', 'R', 30, 41, 30, 51, 1.6], ['l', 'G', 34, 41, 34, 51, 1.6]],
      [['p', 'C', [[28, 40], [37, 40], [35, 53], [32, 50], [29, 53]]], ['e', 'G', 32, 45, 1.7, 1.7]],
    ],
    cloak: [
      // diamond pattern
      [['p', 'G', [[20, 34], [22, 37], [20, 40], [18, 37]]], ['p', 'G', [[17, 46], [19, 49], [17, 52], [15, 49]]]],
      // torn hem
      [['p', 'B', [[11, 59], [15, 51], [19, 57]]], ['p', 'B', [[19, 56], [23, 49], [26, 55]]]],
      // bold stripe
      [['l', 'R', 25, 24, 17, 56, 2.4], ['l', 'G', 28, 24, 20, 54, 1]],
      // clasp + hem trim
      [['e', 'G', 27, 23, 2.4, 2.4], ['e', 'E', 27, 23, 1.1, 1.1], ['l', 'G', 13, 57, 24, 54, 1.2]],
    ],
    bond: [
      [['p', 'E', [[15, 34], [21, 35], [20, 38], [14, 37]]], ['e', 'G', 17, 33, 2, 2]],
      [['p', 'G', [[15, 35], [13, 30], [18, 34]]], ['p', 'G', [[20, 35], [22, 30], [18, 34]]]],
      [['e', 'E', 17, 36, 2.8, 2.8], ['e', 'G', 17, 36, 1.3, 1.3]],
      [['l', 'G', 14, 34, 21, 35, 1.4], ['l', 'R', 14, 37, 20, 38, 1.4]],
      [['p', 'B', [[14, 38], [17, 33], [21, 38], [17, 36]]], ['e', 'E', 17, 35, 1.2, 1.2]],
    ],
  };
  // Extra glowing accent for exotics, per part id (drawn over the variant)
  const PART_EXOTIC = {
    head: [['e', 'E', 32, 5, 1.7, 1.7]],
    torso: [['e', 'E', 32, 29, 2.2, 2.6]],
    coatTails: [['l', 'E', 19, 60, 27, 60, 1], ['l', 'E', 37, 60, 45, 60, 1]],
    nearArm: [['e', 'E', 43, 22, 2.4, 2.4]],
    farArm: [['e', 'E', 20, 22, 2.1, 2.1]],
    farShoulder: [['e', 'E', 22, 22, 2.1, 2.1]],
    nearLeg: [['e', 'E', 40, 50, 1.9, 1.9]],
    farLeg: [['e', 'E', 24, 50, 1.8, 1.8]],
    boots: [['l', 'E', 25, 59, 42, 59, 1]],
    mark: [['e', 'E', 32, 46, 1.8, 1.8]],
    cloak: [['e', 'E', 21, 31, 1.9, 1.9]],
    bond: [['e', 'E', 17, 36, 2.4, 2.4]],
  };
  /* Theme motifs: the piece name's keywords steer the decor so the silhouette carries the
   * armor's vibe (not an exact copy — pixel-art mood). X = icon accent, Y = icon glow. */
  const THEME_KEYWORDS = [
    ['storm', /雷|電|嵐|稲妻|霹靂|storm|thunder|arc/i],
    ['flame', /炎|火|太陽|陽|灼|燃|鳳凰|不死鳥|solar|flame|phoenix/i],
    ['frost', /氷|凍|雪|霜|極寒|stasis|frost|ice/i],
    ['shadow', /影|闇|夜|月|冥|亡霊|幽|void|shadow|night|moon/i],
    ['royal', /王|冠|玉座|皇帝|女王|royal|crown|king|queen/i],
    ['dragon', /竜|龍|ドラゴン|dragon/i],
    ['beast', /獣|狼|熊|虎|牙|爪|野性|beast|wolf|bear/i],
    ['machine', /機械|機工|鋼鉄|歯車|回路|machine|mech|iron/i],
    ['holy', /聖|天使|光輝|神聖|holy|angel|saint/i],
    ['death', /死|骸|骨|墓|屍|death|skull|grave/i],
    ['star', /星|宇宙|虚空|銀河|彗星|star|cosmos|void/i],
    ['nature', /森|葉|花|蔦|strand|nature|thorn/i],
    ['sea', /海|潮|波|深淵|sea|tide|abyss/i],
  ];
  function themeFromName(name) {
    const s = String(name || '');
    for (const [theme, re] of THEME_KEYWORDS) if (re.test(s)) return theme;
    return null;
  }
  // Motif shapes per theme, keyed by part id (head / torso / arms / class item carry the theme)
  const THEME_DECOR = {
    storm: { head: [['p', 'Y', [[34, 0], [30, 7], [32, 7], [30, 12], [36, 5], [33, 5]]]],
      torso: [['p', 'Y', [[33, 24], [30, 30], [32, 30], [31, 34], [35, 28], [33, 28]]]],
      nearArm: [['p', 'Y', [[46, 17], [42, 24], [44, 24], [43, 28], [48, 22], [46, 22]]]],
      cloak: [['p', 'Y', [[22, 32], [18, 40], [20, 40], [19, 46], [24, 38], [22, 38]]]],
      mark: [['p', 'Y', [[33, 42], [31, 46], [32, 46], [32, 49], [34, 45], [33, 45]]]],
      bond: [['p', 'Y', [[18, 32], [16, 37], [17, 37], [17, 40], [20, 35], [18, 35]]]] },
    flame: { head: [['p', 'X', [[27, 8], [26, 1], [30, 5]]], ['p', 'Y', [[32, 6], [33, -1], [36, 6]]], ['p', 'X', [[37, 8], [39, 2], [35, 6]]]],
      torso: [['p', 'X', [[29, 33], [32, 26], [35, 33], [32, 31]]], ['e', 'Y', 32, 31, 1.5, 2.2]],
      nearArm: [['p', 'X', [[39, 21], [38, 14], [43, 19]]], ['p', 'Y', [[45, 20], [46, 13], [49, 20]]]],
      cloak: [['p', 'X', [[13, 57], [16, 48], [19, 55]]], ['p', 'Y', [[19, 54], [22, 46], [24, 53]]]],
      mark: [['p', 'Y', [[30, 50], [32, 43], [34, 50], [32, 48]]]],
      bond: [['p', 'Y', [[15, 37], [17, 31], [20, 37], [17, 35]]]] },
    frost: { head: [['p', 'X', [[27, 7], [24, 0], [30, 4]]], ['p', 'Y', [[34, 5], [36, -1], [38, 6]]]],
      torso: [['p', 'X', [[32, 24], [35, 29], [32, 34], [29, 29]]], ['l', 'Y', 32, 25, 32, 33, 1]],
      nearArm: [['p', 'X', [[41, 20], [40, 13], [45, 18]]], ['p', 'Y', [[47, 20], [49, 14], [51, 21]]]],
      cloak: [['p', 'X', [[16, 49], [19, 41], [21, 49]]], ['l', 'Y', 18, 43, 18, 50, 1]],
      mark: [['p', 'X', [[32, 42], [34, 46], [32, 50], [30, 46]]]],
      bond: [['p', 'X', [[15, 37], [17, 32], [20, 37]]]] },
    shadow: { head: [['p', 'N', [[24, 13], [27, 4], [32, 8], [37, 4], [40, 13], [36, 10], [32, 12], [28, 10]]], ['e', 'Y', 37, 7, 1.9, 1.9], ['e', 'N', 38, 6, 1.6, 1.6]],
      torso: [['e', 'Y', 35, 27, 2.4, 2.4], ['e', 'N', 36, 26, 2, 2]],
      nearArm: [['p', 'N', [[38, 22], [43, 15], [48, 22], [43, 20]]]],
      cloak: [['e', 'Y', 20, 36, 2.7, 2.7], ['e', 'C', 21, 35, 2.3, 2.3]],
      mark: [['e', 'Y', 32, 46, 2.1, 2.1], ['e', 'C', 33, 45, 1.7, 1.7]],
      bond: [['e', 'Y', 17, 36, 2.1, 2.1], ['e', 'N', 18, 35, 1.7, 1.7]] },
    royal: { head: [['p', 'X', [[26, 8], [26, 2], [29, 6], [32, 1], [35, 6], [38, 2], [38, 8]]], ['e', 'Y', 32, 7, 1.4, 1.4]],
      torso: [['p', 'X', [[28, 27], [32, 31], [36, 27], [36, 33], [28, 33]]], ['e', 'Y', 32, 30, 1.6, 1.6]],
      nearArm: [['e', 'X', 43, 21, 6.5, 4], ['e', 'Y', 43, 20, 1.6, 1.6]],
      cloak: [['l', 'X', 14, 55, 24, 52, 1.8], ['e', 'Y', 20, 42, 1.9, 1.9]],
      mark: [['p', 'X', [[29, 43], [32, 48], [35, 43], [35, 49], [29, 49]]]],
      bond: [['l', 'X', 14, 35, 21, 36, 2], ['e', 'Y', 17, 35, 1.4, 1.4]] },
    dragon: { head: [['p', 'X', [[27, 9], [19, 1], [21, 12]]], ['p', 'X', [[37, 9], [45, 1], [43, 12]]]],
      torso: [['p', 'X', [[26, 26], [32, 30], [38, 26], [36, 34], [28, 34]]], ['l', 'Y', 29, 32, 35, 32, 1]],
      nearArm: [['p', 'X', [[40, 20], [35, 12], [44, 17]]], ['p', 'X', [[46, 19], [48, 11], [51, 19]]]],
      cloak: [['p', 'X', [[15, 42], [22, 35], [23, 47], [17, 52]]]],
      mark: [['p', 'X', [[30, 42], [32, 48], [34, 42], [34, 49], [30, 49]]]],
      bond: [['p', 'X', [[15, 37], [13, 31], [17, 35]]], ['p', 'X', [[20, 37], [22, 31], [18, 35]]]] },
    beast: { head: [['p', 'X', [[27, 8], [26, 1], [31, 6]]], ['p', 'X', [[37, 8], [38, 1], [33, 6]]]],
      torso: [['l', 'X', 28, 26, 30, 33, 1.4], ['l', 'X', 32, 26, 34, 33, 1.4], ['l', 'X', 36, 26, 38, 33, 1.4]],
      nearArm: [['p', 'X', [[52, 33], [58, 31], [53, 37]]], ['p', 'X', [[53, 38], [59, 38], [54, 41]]]],
      cloak: [['l', 'X', 18, 34, 15, 52, 1.8], ['l', 'X', 23, 32, 20, 50, 1.8]],
      mark: [['l', 'X', 30, 43, 31, 49, 1.2], ['l', 'X', 34, 43, 35, 49, 1.2]],
      bond: [['p', 'X', [[15, 37], [14, 32], [17, 35]]], ['p', 'X', [[20, 37], [21, 32], [18, 35]]]] },
    machine: { head: [['l', 'B', 28, 6, 23, -1, 1.2], ['e', 'Y', 22, -1, 1.6, 1.6], ['r', 'X', 30, 8, 34, 10]],
      torso: [['e', 'X', 32, 29, 3.6, 3.6], ['e', 'N', 32, 29, 1.6, 1.6], ['l', 'Y', 32, 25, 32, 33, 1]],
      nearArm: [['r', 'X', 49, 32, 55, 35], ['e', 'Y', 52, 37, 1.6, 1.6]],
      cloak: [['l', 'X', 19, 30, 15, 53, 1.4], ['e', 'Y', 17, 42, 1.6, 1.6]],
      mark: [['e', 'X', 32, 46, 2.4, 2.4], ['e', 'Y', 32, 46, 1.1, 1.1]],
      bond: [['l', 'X', 14, 35, 21, 36, 2], ['e', 'Y', 17, 35, 1.3, 1.3]] },
    holy: { head: [['e', 'Y', 32, 0, 5.5, 1.8], ['e', 'N', 32, 0, 3.8, 1]],
      torso: [['l', 'Y', 32, 25, 32, 34, 1.8], ['l', 'Y', 28, 28, 36, 28, 1.8]],
      nearArm: [['e', 'Y', 43, 19, 5, 1.7], ['e', 'W', 43, 19, 3.2, 0.9]],
      cloak: [['l', 'Y', 20, 32, 18, 52, 1.4], ['l', 'Y', 15, 41, 24, 40, 1.4]],
      mark: [['l', 'Y', 32, 42, 32, 50, 1.4], ['l', 'Y', 29, 45, 35, 45, 1.4]],
      bond: [['e', 'Y', 17, 33, 3.6, 1.4]] },
    death: { head: [['e', 'W', 32, 8, 4.8, 4.2], ['r', 'N', 29, 7, 30, 10], ['r', 'N', 34, 7, 35, 10]],
      torso: [['l', 'W', 28, 27, 36, 33, 1.6], ['l', 'W', 36, 27, 28, 33, 1.6], ['e', 'Y', 32, 30, 1.4, 1.4]],
      nearArm: [['p', 'W', [[41, 21], [43, 14], [47, 21]]], ['r', 'N', 42, 18, 44, 20]],
      cloak: [['e', 'W', 19, 40, 3.2, 3.2], ['r', 'N', 16, 39, 18, 42], ['r', 'N', 20, 39, 22, 42]],
      mark: [['e', 'W', 32, 46, 2.4, 2.4], ['r', 'N', 30, 45, 31, 47], ['r', 'N', 33, 45, 34, 47]],
      bond: [['e', 'W', 17, 35, 2.4, 2.4], ['r', 'N', 15, 34, 16, 36], ['r', 'N', 18, 34, 19, 36]] },
    star: { head: [['p', 'Y', [[32, -2], [33, 2], [37, 2], [34, 5], [35, 9], [32, 6], [29, 9], [30, 5], [27, 2], [31, 2]]]],
      torso: [['p', 'Y', [[32, 25], [33, 28], [37, 28], [34, 31], [35, 34], [32, 32], [29, 34], [30, 31], [27, 28], [31, 28]]]],
      nearArm: [['e', 'Y', 43, 20, 2.1, 2.1], ['l', 'Y', 39, 20, 47, 20, 1], ['l', 'Y', 43, 16, 43, 24, 1]],
      cloak: [['e', 'Y', 19, 38, 1.8, 1.8], ['e', 'Y', 15, 48, 1.3, 1.3], ['e', 'Y', 23, 50, 1.1, 1.1]],
      mark: [['e', 'Y', 32, 46, 1.8, 1.8]],
      bond: [['e', 'Y', 17, 35, 1.8, 1.8]] },
    nature: { head: [['p', 'X', [[28, 7], [23, 0], [31, 4]]], ['p', 'X', [[35, 6], [40, 0], [38, 8]]]],
      torso: [['l', 'X', 28, 34, 36, 25, 1.6], ['e', 'Y', 34, 28, 2, 1.5]],
      nearArm: [['p', 'X', [[41, 20], [36, 13], [45, 17]]]],
      cloak: [['l', 'X', 22, 28, 15, 55, 1.6], ['e', 'Y', 18, 40, 2, 1.5]],
      mark: [['e', 'X', 32, 46, 2.1, 2.8]],
      bond: [['e', 'X', 17, 35, 2.4, 1.7]] },
    sea: { head: [['p', 'X', [[25, 10], [18, 7], [21, 15]]], ['p', 'X', [[39, 10], [46, 7], [43, 15]]]],
      torso: [['l', 'X', 26, 29, 30, 26, 1.6], ['l', 'X', 32, 30, 36, 27, 1.6], ['l', 'Y', 26, 33, 38, 33, 1]],
      nearArm: [['p', 'X', [[41, 20], [50, 13], [48, 22]]]],
      cloak: [['l', 'X', 14, 52, 20, 48, 1.6], ['l', 'X', 17, 56, 24, 52, 1.6]],
      mark: [['l', 'X', 29, 46, 32, 43, 1.4], ['l', 'X', 32, 48, 35, 45, 1.4]],
      bond: [['l', 'X', 15, 36, 17, 33, 1.4], ['l', 'X', 17, 38, 20, 35, 1.4]] },
  };
  /* Set motif: pieces of one series share a small accent pattern (diamond / stripes / chevron /
   * dots, chosen by the set name hash) so a matched set reads as one design. */
  function setMotifShapes(part, setSeed) {
    if (!setSeed) return [];
    const kind = armorHash('set:' + setSeed) % 4;
    const spots = { head: [32, 10], torso: [32, 35], nearArm: [52, 37], farArm: [16, 34], nearLeg: [41, 56], farLeg: [24, 56], boots: [32, 58], cloak: [18, 53], mark: [32, 50], bond: [17, 39], coatTails: [32, 58] };
    const s = spots[part.id];
    if (!s) return [];
    const [x, y] = s;
    if (kind === 0) return [['p', 'X', [[x, y - 2], [x + 2, y], [x, y + 2], [x - 2, y]]]];
    if (kind === 1) return [['l', 'X', x - 3, y - 1, x + 3, y - 1, 1.2], ['l', 'X', x - 3, y + 1, x + 3, y + 1, 1.2]];
    if (kind === 2) return [['p', 'X', [[x - 3, y - 2], [x, y + 1], [x + 3, y - 2], [x + 3, y], [x, y + 3], [x - 3, y]]]];
    return [['e', 'X', x - 3, y, 1.2, 1.2], ['e', 'Y', x, y, 1.4, 1.4], ['e', 'X', x + 3, y, 1.2, 1.2]];
  }
  function partDecorShapes(part, look) {
    if (!look || look.seed == null || look.seed === '') return [];
    const variants = PART_DECOR[part.id];
    if (!variants) return [];
    const idx = armorHash(look.seed + ':' + part.slot) % variants.length;
    // a name theme replaces the generic variant (not stacked) so motifs stay readable
    const theme = look.theme || themeFromName(look.seed);
    const themed = theme && THEME_DECOR[theme] && THEME_DECOR[theme][part.id];
    const shapes = themed ? [...themed] : [...variants[idx]];
    shapes.push(...setMotifShapes(part, look.setSeed));
    if (look.exotic && PART_EXOTIC[part.id]) shapes.push(...PART_EXOTIC[part.id]);
    return shapes;
  }
  /* One part, shaded with its own outline. slotPal: { head: {W:..}, arms: {...}, ... } re-skins a slot
   * without touching the others. slotLook (see above) adds the piece's shape variant. */
  function shadePart(key, id, elementColor, slotPal, slotLook) {
    const part = GUARDIANS[key].parts.find(p => p.id === id);
    const shapes = xformShapes(key, part.id, [...part.shapes, ...partDecorShapes(part, slotLook && slotLook[part.slot])]);
    return shadeLit(64, 64, shapes, guardianMats(key, elementColor, slotPal && slotPal[part.slot]));
  }
  // Whole guardian at rest: ground shadow, then parts overlaid back to front
  function composeGuardian(key, elementColor, slotPal, slotLook) {
    let out = null;
    for (const part of GUARDIANS[key].parts) {
      const img = shadePart(key, part.id, elementColor, slotPal, slotLook);
      if (!out) {
        out = { w: img.w, h: img.h, data: new Uint8ClampedArray(img.data.length) };
        // flat dark ground shadow (the reference art's grounding ellipse)
        for (let y = 0; y < out.h; y++) for (let x = 0; x < out.w; x++) {
          const dx = (x - 33) / 19, dy = (y - 64.5) / 2.4;
          if (dx * dx + dy * dy <= 1) {
            const i = (y * out.w + x) * 4;
            out.data[i] = 10; out.data[i + 1] = 12; out.data[i + 2] = 28; out.data[i + 3] = 170;
          }
        }
      }
      for (let i = 0; i < img.data.length; i += 4) if (img.data[i + 3]) out.data.set(img.data.subarray(i, i + 4), i);
    }
    return out;
  }
  // Legacy: all shapes in one raster (single-part shading)
  function guardianRows(key) {
    const ck = key + ':*';
    if (!partCache.has(ck)) partCache.set(ck, rasterize(64, 64, GUARDIANS[key].parts.flatMap(p => xformShapes(key, p.id, p.shapes))));
    return partCache.get(ck);
  }

  /* ---------------- enemies (48x48, facing left toward the player; ground at y≈46) ----------------
   * Shape-built like the guardians (see rasterize), drawn back to front. Materials follow the faction
   * palettes in sprites.js: B body, b far/shadowed limbs (B group), H light plates, D dark/inner,
   * S secondary plates, C cloth, c cloth shade, G gun metal, E eye glow, W element glow. */
  const ENEMY_SHAPES = {
    // Hive — lanky, hunched, clawed; glowing head slits
    thrall: [
      ['l', 'b', 26, 31, 30, 39, 3], ['l', 'b', 30, 39, 27, 46, 3],
      ['l', 'b', 22, 18, 14, 27, 3], ['l', 'b', 14, 27, 9, 35, 2], ['l', 'D', 9, 35, 6, 39, 1], ['l', 'D', 9, 35, 9, 40, 1],
      ['p', 'B', [[16, 15], [30, 13], [35, 21], [31, 30], [21, 31], [15, 24]]],
      ['l', 'D', 21, 20, 29, 19, 1], ['l', 'D', 21, 23, 30, 22, 1], ['l', 'D', 22, 26, 30, 25, 1],
      ['e', 'B', 27, 31, 5, 3],
      ['l', 'B', 24, 32, 20, 39, 4], ['l', 'B', 20, 39, 23, 45, 3], ['p', 'D', [[18, 44], [26, 44], [26, 46], [17, 46]]],
      ['e', 'H', 13, 15, 6.5, 5], ['p', 'D', [[7, 15], [13, 17], [12, 20], [8, 19]]],
      ['l', 'E', 9, 13, 13, 12, 1], ['l', 'E', 9, 16, 12, 16, 1],
      ['l', 'B', 19, 18, 12, 26, 3], ['l', 'B', 12, 26, 6, 32, 3],
      ['l', 'D', 6, 32, 2, 35, 1], ['l', 'D', 6, 32, 4, 38, 1], ['l', 'D', 6, 32, 7, 38, 1],
    ],
    // Hive — bone armor, crested carapace, three green eyes, shredder
    acolyte: [
      ['l', 'b', 26, 31, 28, 39, 4], ['l', 'b', 28, 39, 27, 46, 4],
      ['l', 'b', 29, 16, 33, 26, 4], ['l', 'b', 33, 26, 30, 31, 3],
      ['l', 'B', 21, 31, 19, 39, 5], ['l', 'B', 19, 39, 20, 45, 4], ['p', 'D', [[15, 44], [24, 44], [24, 46], [14, 46]]],
      ['p', 'B', [[15, 13], [32, 13], [31, 25], [27, 32], [19, 32], [16, 24]]],
      ['l', 'H', 18, 17, 29, 17, 1], ['l', 'H', 18, 20, 29, 20, 1], ['l', 'H', 19, 23, 28, 23, 1],
      ['r', 'D', 18, 27, 29, 30],
      ['p', 'C', [[19, 30], [28, 30], [27, 41], [23, 38], [20, 41]]],
      ['p', 'H', [[11, 9], [17, 1], [25, 4], [26, 10], [21, 14], [13, 13]]], ['p', 'D', [[10, 9], [17, 8], [18, 14], [11, 13]]],
      ['r', 'E', 12, 9, 13, 9], ['r', 'E', 15, 10, 16, 10], ['r', 'E', 12, 12, 13, 12],
      ['l', 'B', 20, 16, 14, 24, 4],
      ['p', 'G', [[3, 21], [16, 20], [17, 26], [4, 27]]], ['l', 'G', 11, 26, 13, 30, 2], ['r', 'W', 5, 22, 8, 23], ['r', 'W', 4, 25, 6, 25],
    ],
    // Hive — hulking, spiked pauldrons, horned crest, glowing core, boomer
    knight: [
      ['l', 'b', 28, 30, 31, 38, 6], ['l', 'b', 31, 38, 30, 46, 6],
      ['e', 'b', 35, 13, 7, 5.5], ['p', 'b', [[32, 10], [38, 1], [41, 11]]], ['l', 'b', 36, 17, 37, 28, 5],
      ['p', 'C', [[17, 30], [32, 30], [30, 45], [25, 41], [19, 45]]], ['l', 'c', 24, 32, 24, 42, 1],
      ['l', 'B', 19, 30, 16, 38, 7], ['l', 'B', 16, 38, 17, 45, 6], ['p', 'D', [[10, 44], [23, 44], [23, 46], [9, 46]]],
      ['p', 'B', [[12, 12], [36, 12], [38, 22], [32, 32], [16, 32], [11, 22]]],
      ['p', 'S', [[16, 15], [32, 15], [30, 25], [18, 25]]], ['e', 'E', 24, 19, 2.5, 2.5], ['l', 'D', 24, 22, 24, 31, 1],
      ['e', 'H', 12, 14, 8, 6], ['p', 'H', [[6, 12], [5, 3], [12, 9]]], ['p', 'H', [[11, 9], [13, 1], [17, 9]]],
      ['e', 'D', 19, 9, 5.5, 5], ['p', 'H', [[14, 8], [19, -1], [27, 2], [25, 8]]], ['l', 'H', 21, 3, 30, 0, 2],
      ['r', 'E', 14, 9, 17, 10],
      ['l', 'B', 12, 18, 9, 28, 6],
      ['p', 'G', [[0, 26], [16, 25], [17, 32], [1, 33]]], ['r', 'W', 2, 28, 6, 30], ['e', 'B', 11, 30, 3, 3],
    ],
    // Hive — floating, spiked crown, tattered robes, casting orb
    wizard: [
      ['p', 'c', [[13, 26], [35, 26], [37, 44], [32, 40], [28, 47], [24, 41], [20, 47], [16, 40], [11, 44]]],
      ['l', 'b', 31, 15, 39, 22, 3], ['l', 'b', 39, 22, 42, 15, 2], ['l', 'D', 42, 15, 44, 12, 1],
      ['p', 'B', [[16, 13], [32, 13], [33, 27], [15, 27]]],
      ['l', 'H', 19, 17, 29, 17, 1], ['l', 'H', 19, 20, 29, 20, 1], ['l', 'H', 20, 23, 28, 23, 1],
      ['p', 'C', [[17, 26], [31, 26], [30, 40], [27, 36], [24, 44], [21, 36], [18, 40]]],
      ['e', 'B', 22, 9, 5.5, 5.5],
      ['p', 'H', [[16, 8], [14, -1], [19, 5], [22, -2], [25, 5], [30, -1], [28, 8]]],
      ['e', 'D', 21, 11, 3.5, 3], ['r', 'E', 19, 10, 19, 10], ['r', 'E', 22, 10, 22, 10],
      ['l', 'B', 17, 15, 9, 21, 3], ['l', 'B', 9, 21, 5, 15, 2],
      ['e', 'W', 5, 11, 3.5, 3.5],
    ],
    // Fallen — slim, cloaked, four-eyed mask, shock pistol
    dreg: [
      ['p', 'C', [[22, 12], [33, 13], [36, 37], [31, 34], [26, 39], [22, 31]]],
      ['l', 'b', 27, 29, 31, 37, 3], ['l', 'b', 31, 37, 29, 46, 3],
      ['l', 'b', 27, 15, 31, 23, 3], ['l', 'b', 31, 23, 27, 29, 2],
      ['l', 'B', 22, 29, 19, 37, 4], ['l', 'B', 19, 37, 22, 45, 3], ['p', 'D', [[16, 44], [25, 44], [25, 46], [15, 46]]],
      ['p', 'B', [[17, 13], [29, 13], [28, 23], [25, 30], [19, 30], [17, 22]]],
      ['r', 'H', 19, 15, 25, 18], ['r', 'D', 19, 26, 26, 28],
      ['l', 'b', 26, 22, 29, 29, 3], ['l', 'b', 29, 29, 25, 33, 2],          // far lower arm
      ['l', 'B', 20, 22, 14, 28, 3], ['l', 'B', 14, 28, 9, 26, 3], ['e', 'B', 8, 26, 1.6, 1.6],   // near lower arm + hand
      ['l', 'S', 18, 6, 22, 1, 2],
      ['p', 'S', [[12, 5], [20, 4], [22, 10], [19, 14], [13, 13], [10, 9]]],
      ['e', 'D', 13, 10, 3, 2.5], ['r', 'E', 11, 8, 11, 8], ['r', 'E', 14, 8, 14, 8], ['r', 'E', 12, 10, 12, 10], ['r', 'E', 15, 10, 15, 10],
      ['l', 'B', 18, 15, 12, 21, 3], ['l', 'B', 12, 21, 8, 19, 3],
      ['p', 'G', [[2, 16], [9, 16], [9, 20], [4, 20]]], ['r', 'W', 2, 17, 3, 18],
    ],
    // Fallen — tall, house cloak, horned helm, four arms, wire rifle
    vandal: [
      ['p', 'C', [[21, 9], [34, 10], [37, 41], [31, 37], [27, 43], [22, 35]]], ['l', 'c', 30, 14, 33, 38, 1],
      ['l', 'b', 27, 28, 31, 36, 4], ['l', 'b', 31, 36, 28, 46, 3],
      ['l', 'b', 27, 13, 32, 20, 3], ['l', 'b', 32, 20, 28, 24, 2],
      ['l', 'B', 21, 28, 18, 36, 4], ['l', 'B', 18, 36, 21, 45, 4], ['p', 'D', [[15, 44], [25, 44], [25, 46], [14, 46]]],
      ['p', 'B', [[16, 11], [29, 11], [29, 22], [26, 29], [18, 29], [16, 20]]],
      ['p', 'H', [[18, 13], [27, 13], [26, 19], [19, 19]]], ['r', 'D', 18, 25, 27, 27],
      ['l', 'b', 26, 21, 30, 28, 3], ['l', 'b', 30, 28, 26, 32, 2],          // far lower arm
      ['l', 'B', 20, 21, 14, 27, 3], ['l', 'B', 14, 27, 9, 25, 3], ['e', 'B', 8, 25, 1.6, 1.6],   // near lower arm + hand
      ['l', 'S', 17, 4, 23, -1, 2], ['l', 'S', 19, 6, 25, 3, 2],
      ['p', 'S', [[11, 3], [19, 2], [21, 8], [18, 12], [12, 11], [9, 7]]],
      ['e', 'D', 12, 8, 3, 2.5], ['r', 'E', 10, 6, 10, 6], ['r', 'E', 13, 6, 13, 6], ['r', 'E', 11, 8, 11, 8], ['r', 'E', 14, 8, 14, 8],
      ['l', 'B', 17, 13, 11, 18, 3],
      ['p', 'G', [[0, 15], [18, 14], [18, 17], [1, 18]]], ['r', 'G', 8, 12, 12, 14], ['r', 'W', 1, 16, 2, 16], ['r', 'W', 9, 12, 10, 12],
    ],
    // Fallen — bulky, caped, crested helm, shock rifle
    captain: [
      ['p', 'C', [[18, 8], [38, 9], [42, 44], [34, 40], [29, 46], [21, 38]]], ['l', 'c', 34, 12, 38, 40, 1],
      ['l', 'b', 29, 28, 33, 36, 6], ['l', 'b', 33, 36, 30, 46, 5],
      ['e', 'b', 33, 11, 6, 4.5], ['l', 'b', 34, 14, 36, 24, 4],
      ['l', 'B', 21, 28, 17, 36, 6], ['l', 'B', 17, 36, 20, 45, 5], ['p', 'D', [[13, 44], [25, 44], [25, 46], [12, 46]]],
      ['p', 'B', [[13, 10], [33, 10], [34, 22], [29, 30], [17, 30], [13, 20]]],
      ['p', 'H', [[16, 12], [30, 12], [29, 20], [17, 20]]], ['r', 'D', 16, 26, 30, 29], ['r', 'S', 22, 26, 24, 29],
      ['l', 'b', 29, 22, 33, 30, 4], ['l', 'b', 33, 30, 29, 35, 3],          // far lower arm
      ['l', 'B', 19, 22, 13, 29, 4], ['l', 'B', 13, 29, 7, 27, 4], ['e', 'B', 6, 27, 2, 2],       // near lower arm + hand
      ['l', 'S', 15, 2, 27, -2, 3], ['l', 'S', 18, 4, 28, 3, 2],
      ['p', 'S', [[10, 1], [22, 0], [24, 7], [20, 13], [12, 12], [8, 6]]],
      ['e', 'D', 13, 8, 4, 3], ['r', 'E', 10, 6, 11, 6], ['r', 'E', 14, 6, 15, 6], ['r', 'E', 11, 9, 11, 9], ['r', 'E', 15, 9, 15, 9],
      ['l', 'B', 12, 15, 7, 23, 4],
      ['p', 'G', [[0, 20], [16, 19], [16, 24], [1, 25]]], ['r', 'W', 1, 21, 3, 22], ['l', 'G', 9, 24, 10, 28, 2],
    ],
    // Fallen — floating sphere, spiked crown, great eye
    servitor: [
      ['l', 'b', 24, 1, 24, 9, 3], ['l', 'b', 11, 9, 15, 14, 3], ['l', 'b', 37, 9, 33, 14, 3],
      ['l', 'b', 6, 24, 11, 24, 3], ['l', 'b', 42, 24, 37, 24, 3],
      ['l', 'b', 20, 37, 18, 46, 2], ['l', 'b', 28, 37, 30, 46, 2], ['l', 'b', 24, 38, 24, 47, 2],
      ['e', 'B', 24, 24, 15, 15],
      ['e', 'H', 24, 24, 12, 12], ['e', 'D', 24, 24, 10, 10],
      ['e', 'E', 23, 24, 7, 7], ['e', 'W', 22, 23, 3, 3],
    ],
    // Vex — bronze frame, red head eye, glowing chest core
    goblin: [
      ['l', 'b', 27, 27, 30, 36, 3], ['l', 'b', 30, 36, 27, 46, 3],
      ['l', 'b', 27, 13, 30, 22, 3], ['l', 'b', 30, 22, 28, 29, 2],
      ['l', 'B', 21, 27, 18, 36, 4], ['l', 'B', 18, 36, 21, 45, 3], ['p', 'D', [[15, 44], [24, 44], [23, 46], [14, 46]]],
      ['e', 'D', 24, 27, 5, 3],
      ['p', 'B', [[16, 12], [31, 12], [29, 21], [25, 26], [21, 26], [18, 21]]],
      ['e', 'W', 23, 17, 3, 3], ['l', 'D', 24, 21, 24, 26, 2],
      ['p', 'B', [[17, 1], [27, 1], [28, 8], [26, 11], [18, 11], [16, 8]]], ['l', 'H', 18, 1, 26, 1, 1],
      ['e', 'D', 19, 6, 3, 3], ['e', 'E', 19, 6, 1.6, 1.6],
      ['l', 'B', 17, 13, 12, 20, 3], ['l', 'B', 12, 20, 8, 18, 3],
      ['p', 'G', [[1, 15], [10, 15], [10, 19], [2, 19]]], ['r', 'W', 1, 16, 2, 17],
    ],
    // Vex — floating shell with fins and a red eye
    harpy: [
      ['p', 'b', [[7, 9], [18, 17], [10, 27]]], ['p', 'b', [[41, 9], [30, 17], [38, 27]]], ['p', 'b', [[18, 29], [30, 29], [24, 43]]],
      ['l', 'D', 14, 28, 12, 37, 1], ['l', 'D', 34, 28, 36, 37, 1],
      ['e', 'B', 24, 20, 11, 10],
      ['p', 'H', [[15, 12], [33, 12], [29, 16], [19, 16]]],
      ['e', 'D', 22, 21, 4.5, 4.5], ['e', 'E', 22, 21, 2.2, 2.2],
    ],
    // Vex — massive frame, flat crested head, white core, torch-hammer cannon
    minotaur: [
      ['l', 'b', 29, 28, 33, 37, 6], ['l', 'b', 33, 37, 30, 46, 5],
      ['e', 'b', 35, 14, 6, 5], ['l', 'b', 36, 16, 38, 27, 5],
      ['l', 'B', 20, 28, 16, 37, 7], ['l', 'B', 16, 37, 19, 45, 6], ['p', 'D', [[11, 44], [25, 44], [25, 46], [10, 46]]],
      ['e', 'D', 23, 29, 6, 3],
      ['p', 'B', [[10, 9], [36, 9], [35, 20], [29, 29], [18, 29], [11, 20]]],
      ['e', 'W', 21, 16, 4, 4], ['l', 'D', 17, 22, 29, 22, 1], ['l', 'D', 18, 25, 28, 25, 1],
      ['p', 'B', [[14, 0], [30, 0], [30, 6], [26, 9], [18, 9], [13, 5]]], ['l', 'H', 12, 1, 31, 1, 2],
      ['e', 'D', 18, 5, 2.5, 2.5], ['e', 'E', 18, 5, 1.4, 1.4],
      ['e', 'H', 11, 12, 7, 6],
      ['l', 'B', 11, 16, 7, 26, 6],
      ['p', 'G', [[0, 24], [14, 23], [14, 30], [0, 31]]], ['r', 'W', 1, 26, 4, 28],
    ],
    // Vex — floating core with orbiting shields
    hydra: [
      ['p', 'S', [[30, 4], [44, 10], [42, 31], [34, 27]]],
      ['l', 'b', 20, 33, 18, 46, 2], ['l', 'b', 28, 33, 30, 46, 2], ['l', 'b', 24, 34, 24, 47, 2],
      ['e', 'B', 24, 22, 13, 12],
      ['p', 'H', [[18, 10], [30, 10], [24, 3]]], ['l', 'D', 11, 23, 37, 23, 2],
      ['e', 'D', 18, 19, 5, 5], ['e', 'E', 18, 19, 2.8, 2.8],
      ['p', 'H', [[1, 8], [11, 6], [13, 33], [3, 35]]], ['l', 'D', 6, 10, 8, 31, 1], ['e', 'W', 7, 20, 1.6, 2.5],
    ],
    // Cabal — bulky armor, jetpack, tubed helmet, slug rifle
    legionary: [
      ['p', 'D', [[28, 8], [40, 10], [40, 26], [30, 26]]], ['r', 'G', 34, 5, 37, 9],
      ['l', 'b', 28, 28, 31, 37, 6], ['l', 'b', 31, 37, 30, 46, 6],
      ['e', 'b', 34, 13, 6, 5], ['l', 'b', 34, 16, 34, 26, 5],
      ['l', 'B', 19, 28, 17, 37, 7], ['l', 'B', 17, 37, 18, 45, 7], ['p', 'D', [[11, 44], [25, 44], [25, 46], [10, 46]]],
      ['p', 'B', [[10, 9], [34, 9], [35, 20], [30, 29], [16, 29], [11, 19]]],
      ['p', 'S', [[14, 12], [30, 12], [28, 20], [16, 20]]], ['r', 'D', 15, 25, 31, 28],
      ['e', 'H', 12, 13, 7, 5],
      ['e', 'B', 18, 8, 7, 6], ['p', 'D', [[10, 6], [17, 6], [17, 12], [11, 12]]], ['r', 'E', 10, 7, 15, 9],
      ['l', 'G', 18, 12, 22, 16, 2], ['l', 'G', 14, 13, 16, 17, 2],
      ['l', 'B', 12, 16, 8, 24, 5],
      ['p', 'G', [[0, 21], [16, 20], [16, 25], [1, 26]]], ['r', 'W', 1, 22, 3, 23],
    ],
    // Cabal — tower shield bearer
    phalanx: [
      ['p', 'D', [[28, 8], [40, 10], [40, 26], [30, 26]]], ['r', 'G', 34, 5, 37, 9],
      ['l', 'b', 28, 28, 31, 37, 6], ['l', 'b', 31, 37, 30, 46, 6],
      ['e', 'b', 34, 13, 6, 5], ['l', 'b', 34, 16, 34, 26, 5],
      ['l', 'B', 20, 28, 18, 37, 7], ['l', 'B', 18, 37, 19, 45, 7], ['p', 'D', [[12, 44], [26, 44], [26, 46], [11, 46]]],
      ['p', 'B', [[11, 9], [34, 9], [35, 20], [30, 29], [16, 29], [12, 19]]],
      ['p', 'S', [[15, 12], [30, 12], [28, 20], [17, 20]]], ['r', 'D', 16, 25, 31, 28],
      ['e', 'H', 13, 13, 7, 5],
      ['e', 'B', 20, 8, 7, 6], ['p', 'D', [[12, 6], [19, 6], [19, 12], [13, 12]]], ['r', 'E', 12, 7, 17, 9],
      ['l', 'B', 13, 16, 9, 24, 5],
      ['p', 'S', [[0, 7], [13, 9], [14, 41], [0, 43]]], ['l', 'H', 1, 9, 1, 41, 1], ['l', 's', 12, 11, 12, 39, 1],
      ['p', 'E', [[6, 20], [9, 24], [6, 29], [3, 24]]],
    ],
    // Cabal — small, thin; dome helm with visor; sidearm
    psion: [
      ['l', 'b', 26, 30, 28, 38, 3], ['l', 'b', 28, 38, 27, 46, 3],
      ['l', 'b', 26, 18, 29, 26, 2],
      ['l', 'B', 21, 30, 19, 38, 3], ['l', 'B', 19, 38, 21, 45, 3], ['p', 'D', [[16, 44], [24, 44], [24, 46], [15, 46]]],
      ['p', 'B', [[18, 16], [29, 16], [28, 26], [25, 31], [20, 31], [18, 25]]],
      ['r', 'S', 20, 18, 26, 21], ['r', 'D', 19, 27, 27, 29],
      ['e', 'S', 22, 10, 6, 6], ['l', 'H', 20, 5, 26, 5, 1],
      ['r', 'D', 15, 8, 21, 12], ['r', 'E', 16, 9, 20, 10],
      ['l', 'B', 19, 18, 13, 23, 3],
      ['p', 'G', [[6, 20], [14, 20], [14, 23], [7, 23]]], ['r', 'W', 6, 21, 7, 21],
    ],
    // Cabal — heavy officer: twin-nozzle jetpack, crested helm, big shoulders
    centurion: [
      ['p', 'D', [[28, 6], [42, 8], [42, 26], [30, 26]]], ['r', 'G', 33, 2, 36, 8], ['r', 'G', 38, 3, 41, 9],
      ['l', 'b', 29, 28, 33, 37, 7], ['l', 'b', 33, 37, 31, 46, 6],
      ['e', 'b', 36, 12, 7, 6], ['l', 'b', 36, 15, 36, 27, 5],
      ['l', 'B', 19, 28, 16, 37, 8], ['l', 'B', 16, 37, 18, 45, 7], ['p', 'D', [[9, 44], [26, 44], [26, 46], [8, 46]]],
      ['p', 'B', [[8, 8], [36, 8], [37, 20], [31, 30], [15, 30], [9, 19]]],
      ['p', 'S', [[12, 11], [32, 11], [30, 20], [14, 20]]], ['r', 'D', 14, 26, 32, 29], ['r', 'S', 21, 26, 24, 29],
      ['l', 'S', 19, 3, 27, -1, 2], ['l', 'S', 16, 2, 20, -2, 2],
      ['e', 'H', 10, 12, 8, 6], ['l', 'H', 6, 8, 3, 4, 2],
      ['e', 'B', 17, 7, 7, 6], ['p', 'D', [[9, 5], [17, 5], [17, 11], [10, 11]]], ['r', 'E', 9, 6, 15, 8],
      ['l', 'G', 17, 11, 21, 15, 2],
      ['l', 'B', 10, 16, 7, 25, 6],
      ['p', 'G', [[0, 22], [18, 21], [18, 27], [0, 28]]], ['r', 'W', 1, 23, 4, 25], ['l', 'G', 10, 27, 11, 31, 2],
    ],
  };
  const enemyCache = new Map();
  function enemyRows(tpl) {
    if (!ENEMY_SHAPES[tpl]) return null;
    if (!enemyCache.has(tpl)) enemyCache.set(tpl, rasterize(48, 48, ENEMY_SHAPES[tpl]));
    return enemyCache.get(tpl);
  }

  /* ---------------- motions ----------------
   * Keyframes [k (0..1), pose offsets]. Offsets (sprite px / radians):
   *   dx, dy: whole body · lean: torso rotation around the hip · na / fa: near / far arm rotation
   *   nadx: near arm reach · nl / fl: near / far leg rotation · hd: head rotation */
  const MOTIONS = {
    shoot: { dur: 150, keys: [[0, {}], [0.25, { dx: -1.5, na: -0.22, lean: -0.04 }], [1, {}]] },
    throw: { dur: 560, keys: [[0, {}], [0.38, { lean: -0.18, na: -2.6, fa: 0.4, dx: -2, hd: -0.08 }], [0.58, { lean: 0.22, na: 0.55, fa: -0.35, dx: 4, nl: -0.12, hd: 0.06 }], [1, {}]] },
    punch: { dur: 480, keys: [[0, {}], [0.28, { lean: -0.1, na: 0.6, nadx: -5, dx: -3 }], [0.5, { lean: 0.24, na: -0.05, nadx: 7, dx: 30, dy: -10, fa: 0.5, nl: -0.25, fl: 0.2 }], [0.72, { lean: 0.15, dx: 26, dy: -8, nadx: 4 }], [1, {}]] },
    cast: { dur: 640, keys: [[0, {}], [0.35, { na: -1.7, fa: -1.5, dy: -2, hd: -0.1 }], [0.7, { na: -1.6, fa: -1.4, dy: -2, hd: -0.1 }], [1, {}]] },
    dodge: { dur: 420, keys: [[0, {}], [0.45, { dx: -18, lean: -0.15, dy: -2 }], [1, {}]] },
    hit: { dur: 320, keys: [[0, {}], [0.2, { dx: -4, lean: -0.16, hd: -0.1 }], [1, {}]] },
    super: { dur: 1500, keys: [[0, {}], [0.2, { dy: 4, lean: 0.12, na: 0.6, fa: 0.6, nl: 0.15, fl: -0.15 }], [0.42, { dy: -24, lean: -0.12, na: -2.3, fa: -2.1, hd: -0.15 }], [0.62, { dy: -26, lean: -0.1, na: -2.4, fa: -2.2, hd: -0.15 }], [0.76, { dy: 2, lean: 0.26, na: 0.45, fa: 0.35, nl: -0.2, fl: 0.2 }], [1, {}]] },
  };
  const ease = k => k * k * (3 - 2 * k);
  function motionPose(type, k) {
    const m = MOTIONS[type];
    if (!m) return {};
    const keys = m.keys;
    let i = 0;
    while (i < keys.length - 2 && k > keys[i + 1][0]) i++;
    const [k0, a] = keys[i], [k1, b] = keys[i + 1];
    const t = ease(Math.max(0, Math.min(1, (k - k0) / ((k1 - k0) || 1))));
    const out = {};
    for (const key of new Set([...Object.keys(a), ...Object.keys(b)])) out[key] = (a[key] || 0) + ((b[key] || 0) - (a[key] || 0)) * t;
    return out;
  }

  const api = { ramp, shadeHex, hexToHsl, hslToHex, shadeRows, rasterize, shadeLit, GUARDIANS, CLASS_KEYS, ARMOR_PART_SLOTS, guardianRows, guardianMats, shadePart, composeGuardian, armorHash, PART_DECOR, themeFromName, ENEMY_SHAPES, enemyRows, MOTIONS, motionPose, OUTLINE };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  root.PixelArt = api;
})(typeof globalThis !== 'undefined' ? globalThis : this);
