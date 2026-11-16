/* Tìm 4 ô vuông đen ở góc phiếu ngay trong trình duyệt (dùng cho quét camera trực tiếp).
 * Bản JavaScript của find_corner_markers() trong core/omr_engine.py — không cần mạng, ~10 ms / khung 480px.
 *
 *   SheetDetect.find(gray, w, h) → { corners: [[x,y] × 4] (TL, TR, BR, BL), size } | null
 *   SheetDetect.grayFrom(ctx, w, h) → Uint8Array ảnh xám từ canvas
 */
(function () {
  // Tỉ lệ ngang/dọc giữa tâm 4 ô góc trên phiếu chuẩn (core/omr_layout.json)
  const T_RATIO = (1536.99 - 112.01) / (2196.99 - 112.01);
  const T_LONG = 2196.99 - 112.01;
  const CORNER_PX = 66; // cạnh ô góc trên ảnh chuẩn 1650×2310

  function grayFrom(ctx, w, h) {
    const d = ctx.getImageData(0, 0, w, h).data;
    const g = new Uint8Array(w * h);
    for (let i = 0, j = 0; j < g.length; i += 4, j++) g[j] = (d[i] * 77 + d[i + 1] * 150 + d[i + 2] * 29) >> 8;
    return g;
  }

  // Lọc min/max theo hàng rồi theo cột (ảnh gốc không bị đổi)
  function rankFilter(src, w, h, k, isMax) {
    const r = k >> 1, tmp = new Uint8Array(w * h), out = new Uint8Array(w * h);
    for (let y = 0; y < h; y++) {
      const row = y * w;
      for (let x = 0; x < w; x++) {
        let v = isMax ? 0 : 255;
        const a = Math.max(0, x - r), b = Math.min(w - 1, x + r);
        for (let i = a; i <= b; i++) { const p = src[row + i]; if (isMax ? p > v : p < v) v = p; }
        tmp[row + x] = v;
      }
    }
    for (let x = 0; x < w; x++) {
      for (let y = 0; y < h; y++) {
        let v = isMax ? 0 : 255;
        const a = Math.max(0, y - r), b = Math.min(h - 1, y + r);
        for (let i = a; i <= b; i++) { const p = tmp[i * w + x]; if (isMax ? p > v : p < v) v = p; }
        out[y * w + x] = v;
      }
    }
    return out;
  }

  function gaussian(src, w, h, sigma) {
    const r = Math.max(1, Math.ceil(sigma * 2.5)), ker = [];
    let s = 0;
    for (let i = -r; i <= r; i++) { const v = Math.exp(-(i * i) / (2 * sigma * sigma)); ker.push(v); s += v; }
    for (let i = 0; i < ker.length; i++) ker[i] /= s;
    const tmp = new Float32Array(w * h), out = new Float32Array(w * h);
    for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
      let a = 0;
      for (let i = -r; i <= r; i++) a += src[y * w + Math.min(w - 1, Math.max(0, x + i))] * ker[i + r];
      tmp[y * w + x] = a;
    }
    for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
      let a = 0;
      for (let i = -r; i <= r; i++) a += tmp[Math.min(h - 1, Math.max(0, y + i)) * w + x] * ker[i + r];
      out[y * w + x] = a;
    }
    return out;
  }

  // Chia ảnh cho nền sáng ước lượng → nền giấy ~255 dù có bóng đổ
  function flatten(gray, w, h, k) {
    const f = Math.max(1, Math.floor(k / 9));
    const sw = Math.max(1, Math.floor(w / f)), sh = Math.max(1, Math.floor(h / f));
    const small = new Uint8Array(sw * sh);
    for (let y = 0; y < sh; y++) for (let x = 0; x < sw; x++) {
      let a = 0;
      for (let dy = 0; dy < f; dy++) for (let dx = 0; dx < f; dx++) a += gray[(y * f + dy) * w + x * f + dx];
      small[y * sw + x] = a / (f * f);
    }
    const ks = Math.max(3, Math.floor(k / f) | 1);
    const closed = rankFilter(rankFilter(small, sw, sh, ks, true), sw, sh, ks, false);
    const bg = gaussian(closed, sw, sh, ks / 4);
    const out = new Uint8Array(w * h);
    for (let y = 0; y < h; y++) {
      const fy = Math.min(sh - 1, Math.max(0, (y + 0.5) / f - 0.5)), y0 = Math.floor(fy), y1 = Math.min(sh - 1, y0 + 1), ty = fy - y0;
      for (let x = 0; x < w; x++) {
        const fx = Math.min(sw - 1, Math.max(0, (x + 0.5) / f - 0.5)), x0 = Math.floor(fx), x1 = Math.min(sw - 1, x0 + 1), tx = fx - x0;
        const b = (bg[y0 * sw + x0] * (1 - tx) + bg[y0 * sw + x1] * tx) * (1 - ty) + (bg[y1 * sw + x0] * (1 - tx) + bg[y1 * sw + x1] * tx) * ty;
        out[y * w + x] = Math.min(255, (gray[y * w + x] * 255) / Math.max(b, 1));
      }
    }
    return out;
  }

  function otsu(img) {
    const hist = new Float64Array(256);
    for (let i = 0; i < img.length; i++) hist[img[i]]++;
    const n = img.length;
    let sum = 0; for (let i = 0; i < 256; i++) sum += i * hist[i];
    let sB = 0, wB = 0, best = 0, th = 127;
    for (let t = 0; t < 256; t++) {
      wB += hist[t]; if (!wB) continue;
      const wF = n - wB; if (!wF) break;
      sB += t * hist[t];
      const mB = sB / wB, mF = (sum - sB) / wF, v = wB * wF * (mB - mF) * (mB - mF);
      if (v > best) { best = v; th = t; }
    }
    return th;
  }

  function squareCandidates(gray, w, h) {
    const short = Math.min(w, h);
    const norm = flatten(gray, w, h, Math.floor(short * 0.06));
    const th = otsu(norm);
    let dark = new Uint8Array(w * h);
    for (let i = 0; i < dark.length; i++) dark[i] = norm[i] <= th ? 255 : 0;
    // Mở hình thái: xoá chữ, đường kẻ, ô tròn — chỉ giữ khối đặc
    const k = Math.max(5, Math.floor(short * 0.012));
    dark = rankFilter(rankFilter(dark, w, h, k, false), w, h, k, true);

    // Gán nhãn vùng liên thông (4 hướng) bằng ngăn xếp
    const lab = new Int32Array(w * h), stack = new Int32Array(w * h), cands = [];
    let next = 0;
    for (let s = 0; s < dark.length; s++) {
      if (!dark[s] || lab[s]) continue;
      next++;
      let sp = 0, area = 0, sx = 0, sy = 0, x0 = w, x1 = 0, y0 = h, y1 = 0;
      stack[sp++] = s; lab[s] = next;
      while (sp) {
        const p = stack[--sp], x = p % w, y = (p / w) | 0;
        area++; sx += x; sy += y;
        if (x < x0) x0 = x; if (x > x1) x1 = x; if (y < y0) y0 = y; if (y > y1) y1 = y;
        if (x > 0 && dark[p - 1] && !lab[p - 1]) { lab[p - 1] = next; stack[sp++] = p - 1; }
        if (x < w - 1 && dark[p + 1] && !lab[p + 1]) { lab[p + 1] = next; stack[sp++] = p + 1; }
        if (y > 0 && dark[p - w] && !lab[p - w]) { lab[p - w] = next; stack[sp++] = p - w; }
        if (y < h - 1 && dark[p + w] && !lab[p + w]) { lab[p + w] = next; stack[sp++] = p + w; }
      }
      const bw = x1 - x0 + 1, bh = y1 - y0 + 1;
      if (bw < k || bh < k || bw > short * 0.15 || bh > short * 0.15) continue;
      if (!(bw / bh > 0.6 && bw / bh < 1.6)) continue;
      if (area / (bw * bh) < 0.7) continue;
      cands.push([sx / area, sy / area, Math.sqrt(area)]);
    }
    return cands;
  }

  function order(pts) {
    const pick = (f, max) => pts.reduce((a, b) => ((max ? f(b) > f(a) : f(b) < f(a)) ? b : a));
    return [pick((p) => p[0] + p[1]), pick((p) => p[1] - p[0]), pick((p) => p[0] + p[1], true), pick((p) => p[1] - p[0], true)];
  }
  const dist = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1]);
  function convex(q) {
    let sign = 0;
    for (let i = 0; i < 4; i++) {
      const a = q[i], b = q[(i + 1) % 4], c = q[(i + 2) % 4];
      const cr = (b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0]);
      if (!cr) return false;
      if (sign && Math.sign(cr) !== sign) return false;
      sign = Math.sign(cr);
    }
    return true;
  }
  function quadArea(q) {
    let a = 0;
    for (let i = 0; i < 4; i++) { const p = q[i], n = q[(i + 1) % 4]; a += p[0] * n[1] - n[0] * p[1]; }
    return Math.abs(a) / 2;
  }

  function find(gray, w, h) {
    let cands = squareCandidates(gray, w, h);
    if (cands.length < 4) return null;
    cands.sort((a, b) => b[2] - a[2]);
    cands = cands.slice(0, 14);
    const n = cands.length;
    let best = null, bestScore = -1e9;
    for (let a = 0; a < n; a++) for (let b = a + 1; b < n; b++) for (let c = b + 1; c < n; c++) for (let d = c + 1; d < n; d++) {
      const pick = [cands[a], cands[b], cands[c], cands[d]];
      const sizes = pick.map((p) => p[2]);
      const smax = Math.max(...sizes), smin = Math.min(...sizes);
      // Ô vuông nhỏ chỉ bằng ~0.65 ô góc → 4 ô phải có kích thước sát nhau
      if (smin < 0.78 * smax) continue;
      const q = order(pick.map((p) => [p[0], p[1]]));
      if (new Set(q.map((p) => p.join(','))).size < 4 || !convex(q)) continue;
      const top = dist(q[1], q[0]), bottom = dist(q[2], q[3]), left = dist(q[3], q[0]), right = dist(q[2], q[1]);
      let ratio = (top + bottom) / 2 / ((left + right) / 2), long = (left + right) / 2;
      if (ratio > 1) { ratio = 1 / ratio; long = (top + bottom) / 2; } // phiếu nằm ngang
      if (Math.abs(ratio - T_RATIO) > 0.25 * T_RATIO) continue;
      const exp = (CORNER_PX * long) / T_LONG;
      const med = [...sizes].sort((x, y) => x - y), median = (med[1] + med[2]) / 2;
      const sizeErr = Math.abs(median - exp) / exp;
      if (sizeErr > 0.45) continue;
      const score = quadArea(q) / (w * h) - Math.abs(ratio - T_RATIO) - sizeErr * 0.5 - (smax - smin) / smax;
      if (score > bestScore) { bestScore = score; best = { corners: q, size: median, area: quadArea(q) / (w * h) }; }
    }
    return best;
  }

  window.SheetDetect = { find, grayFrom };
})();
