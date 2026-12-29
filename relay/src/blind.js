// 画面が見えないときの動き方。見えるときに測った速さと、練習して3回続けて合った道だけを使う
import V from './vision.js';

const W = V.GW, hyp = Math.hypot;
export const NEED = 3;                       // 見ながら続けて成功した回数。これより少ないものは、見えないときに使わない
export const MODEL = { w: { v: 3.65, c: -1 }, r: { v: 5.2, c: -1 } };       // 歩いた距離 = 速さ×時間 + ずれ。本物は動き出しが遅く、ずれは約-1マス

// 道を決める。前に歩けた所を優先し、角ごとに止まる
export function plan(atlas, from, to) {
  const trod = {}; for (const i of atlas.trod || []) trod[i] = 1;
  const bad = new Uint8Array(W * V.GH); for (const c in atlas.objs || {}) if (atlas.objs[c] > 1) bad[c] = 1;
  bad[Math.floor(from[1]) * W + Math.floor(from[0])] = 0;
  const R = V.route(atlas.grid, bad, from, to, trod, (atlas.signs || []).map(q => [q.x, q.y]));
  if (!R.ok) return null;
  R.path[R.path.length - 1] = to;
  const G = V.legs(atlas.grid, R.cost, R.path, from);
  return G.pts.slice(1).map((b, i) => { const x = b[0] - G.pts[i][0], y = b[1] - G.pts[i][1], l = hyp(x, y) || 0.01; return [+(x / l).toFixed(4), +(y / l).toFixed(4), +l.toFixed(2), G.run[i] && l > 6 ? 1 : 0]; });
}
// 曲がり角を順に結ぶ
export const lines = P => P.slice(1).map((b, i) => { const x = b[0] - P[i][0], y = b[1] - P[i][1], l = hyp(x, y) || 0.01; return [+(x / l).toFixed(4), +(y / l).toFixed(4), +l.toFixed(2), 0]; }).filter(l => l[2] > 0.2);
// 止まった場所から、道のどこで何に当たったかを出す。返すのは、物があるマス
export function hit(legs, from, at) {
  let p = from, best = null;
  for (const [x, y, l] of legs) { const t = Math.max(0, Math.min(l, (at[0] - p[0]) * x + (at[1] - p[1]) * y)), d = hyp(p[0] + x * t - at[0], p[1] + y * t - at[1]); if (l - t > 0.6 && (!best || d < best.d - 0.2)) best = { d, x, y }; p = [p[0] + x * l, p[1] + y * l]; }
  return best && best.d < 2.5 ? [+(at[0] + best.x).toFixed(1), +(at[1] + best.y).toFixed(1)] : null;
}
// 道を、1回で送れる手順にする。角ごとに止まるので、すべる分が毎回同じになる
export function program(legs, model, bias = [0, 0]) {
  const L = legs.map(l => [...l]), out = []; let sec = 0;
  if (L.length) { const e = L[L.length - 1], x = e[0] * e[2] - bias[0], y = e[1] * e[2] - bias[1], l = hyp(x, y) || 0.01; L[L.length - 1] = [x / l, y / l, l, e[3]]; }        // いつも同じ向きにずれる分を、最後の1本で直す
  for (const [x, y, l, run] of L) {
    const m = model[run ? 'r' : 'w'], t = Math.max(0.05, (l - m.c) / m.v), parts = Math.ceil(t / 50);
    for (let i = 0; i < parts; i++) out.push(`l(${Math.round(x * 100)},${Math.round(-y * 100)})${run ? '+B' : ''} ${(t / parts).toFixed(3)}`);
    out.push('wait 0.45'); sec += t + 0.55;
  }
  return { text: out.join('\n'), sec };
}
// 測った [秒, 進んだマス] から、速さとすべる分を出す
export function fit(P) {
  const f = line(P); if (P.length < 5 || f && f.off < 0.4) return f;
  const L = P.map((_, i) => line(P.filter((_, j) => j !== i))).filter(Boolean).sort((a, b) => a.off - b.off); return L[0] || f;      // 1回だけ外れた値は捨てる
}
function line(P) {
  const n = P.length; if (n < 3) return null;
  const a = P.reduce((s, p) => s + p[0], 0) / n, b = P.reduce((s, p) => s + p[1], 0) / n, k = P.reduce((s, p) => s + (p[0] - a) ** 2, 0);
  const v = P.reduce((s, p) => s + (p[0] - a) * (p[1] - b), 0) / k, c = b - v * a, off = Math.max(...P.map(p => Math.abs(v * p[0] + c - p[1])));
  return v > 1.5 && v < 9 && c > -3 && c < 2 ? { v: +v.toFixed(3), c: +c.toFixed(3), off: +off.toFixed(2), n } : null;
}

/* ---- 振動の波。10バイトずつ [時刻2, 右4, 左4] を、15ミリ秒ごとの形にそろえて比べる */
export function waves(b64) {
  const s = atob(b64), L = []; let cur = null, last = 0, base = 0, prev = null;
  for (let i = 0; i + 9 < s.length; i += 10) {
    let t = s.charCodeAt(i) | s.charCodeAt(i + 1) << 8; if (prev !== null && t < prev - 30000) base += 65536; prev = t; t += base;
    const one = k => { const q = [0, 1, 2, 3].map(j => s.charCodeAt(i + 2 + k + j)); return [(q[1] & 0xfe) / 2, q[3] < 0x40 ? 0 : (q[3] - 0x40) * 2 + (q[2] >> 7), q[0] >> 2 | (q[1] & 1) << 6, q[2] & 127]; };
    const a = one(0), b = one(4), v = Math.max(a[0], a[1]) >= Math.max(b[0], b[1]) ? a : b, on = v[0] || v[1];
    if (on && (!cur || t - last > 180)) { cur = { t, p: [] }; L.push(cur); }
    if (cur) cur.p.push([t - cur.t, ...v]);
    if (on) last = t; else if (cur && t - last > 60) cur = null;
  }
  return L.map(w => { const out = [], end = Math.min(w.p[w.p.length - 1][0] + 15, 1800); let k = 0; for (let t = 0; t < end; t += 15) { while (k + 1 < w.p.length && w.p[k + 1][0] <= t) k++; out.push(w.p[k].slice(1)); } return { t: w.t, ms: end, f: out }; });
}
export function apart(a, b) {               // 0なら同じ、大きいほどちがう
  const n = Math.max(a.length, b.length); let d = 0;
  for (let i = 0; i < n; i++) { const x = a[i] || [0, 0, 0, 0], y = b[i] || [0, 0, 0, 0]; d += Math.abs(x[0] - y[0]) + Math.abs(x[1] - y[1]) + (x[0] && y[0] ? Math.abs(x[2] - y[2]) * 0.4 : 0) + (x[1] && y[1] ? Math.abs(x[3] - y[3]) * 0.4 : 0); }
  return +(d / n / 2).toFixed(1);
}
// 覚えた振動の中で、いちばん近い名前。別の名前と差が小さいときは「見分けられない」
export function guess(book, f) {
  const L = Object.entries(book).map(([n, E]) => [n, Math.min(...E.map(e => apart(e, f)))]).sort((a, b) => a[1] - b[1]);
  if (!L.length) return { name: null, why: 'まだ何も覚えていません' };
  const sure = L[0][1] < 22 && (L.length < 2 || L[1][1] > L[0][1] * 1.6 + 3);
  return { name: sure ? L[0][0] : null, near: L.slice(0, 3), why: sure ? undefined : L[0][1] >= 22 ? '知らない振動です' : 'ほかの振動と見分けられません' };
}
