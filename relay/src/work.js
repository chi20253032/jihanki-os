// 島の作業。歩く、石畳を敷く、日付を変えて増築を進める、そして日付の安全
// C は { room, eye, key, ask, play, wait, stop, end }。どの作業も50秒ほどで一度返り、もう一度呼ぶと続きから進む
const sleep = s => new Promise(r => setTimeout(r, s * 1000)), hyp = Math.hypot, R2 = x => Math.round(x * 100) / 100;

/* ---- 日付の安全。12月31日には、どの道具からも決定を押せない */
export function keys(text, times = 1) {          // 手順を、押す順番だけの列にする
  const L = String(text).split(/[\n;]/).map(x => x.replace(/#.*/, '').trim()).filter(Boolean), out = [];
  const run = (i, sink) => { for (; i < L.length; i++) { const [a, b] = L[i].split(/\s+/);
    if (a === 'end') return i;
    if (a === 'repeat') { const t = []; i = run(i + 1, t); for (let k = 0; k < Math.min(+b || 1, 40) && sink.length < 4000; k++) sink.push(...t); continue; }
    if (['wait', 'free', 'need', 'avoid'].includes(a)) continue;
    for (const k of (a === 'hold' ? b || '' : a).split('+')) sink.push(/^l\(/.test(k) ? 'STICK' : k.toUpperCase()); } return i; };
  const one = []; run(0, one); for (let k = 0; k < Math.min(times || 1, 6); k++) out.push(...one); return out;
}
export const japan = (t = Date.now()) => { const d = new Date(t + 324e5); return [d.getUTCFullYear(), d.getUTCMonth() + 1, d.getUTCDate(), d.getUTCHours(), d.getUTCMinutes()]; };
export const badDay = d => !d || d.length !== 5 || d.some(x => !Number.isInteger(x)) || d[1] === 12 && (d[2] === 31 || d[2] === 30 && d[3] >= 23);       // 30日の23時台は、遊んでいる間に31日になる
const NG = '12月31日にならないように止めました。';
export function guard(K, v, now = japan()) {     // 止める理由。よければ null。v は画面の様子（見えないときは null）
  const parts = [[]]; for (const k of K) if (k === 'HOME') parts.push([]); else parts[parts.length - 1].push(k);
  const A = L => L.filter(k => k === 'A').length;
  if (parts.slice(1).some(L => A(L) > (v ? 4 : 3))) return NG + 'HOMEのあとに決定を何度も押す手順は使えません。日付は lap で変えてください';
  const L = parts[0], n = A(L); if (!n) return null;
  if (!v || !v.flat) return null;
  if (v.kind === 'date') {
    if (badDay(v.date)) return NG + (v.date ? `今の画面は${v.date[1]}月${v.date[2]}日${v.date[3]}時です` : '日付を読めないので、決定は押せません');
    if (L.slice(0, L.indexOf('A')).some(k => ['UP', 'DOWN', 'STICK'].includes(k))) return NG + '日付を変える操作と決定は、分けて送ってください。間に日付を読みます';
    return n > 1 ? NG + '決定は1回だけにしてください' : null;
  }
  if (v.kind === 'clock') return now[1] === 12 && now[2] === 31 ? NG + '今日は本当の31日なので、時刻の設定は触れません' : n > 1 ? NG + 'この画面では、決定を1回ずつ送ってください' : null;
  return n > 2 ? NG + '設定の画面では、決定は2回までにしてください' : null;
}
// 道具から来た手順を、送る前に確かめる
export async function safe(name, a, room, eye, key) {
  let K;
  if (name === 'press') K = keys(`${String(a.keys || '').replace(/\s/g, '')} 0.1`, a.times);
  else if (name === 'play' || name === 'play_look') K = keys(a.text, a.times);
  else if (name === 'skill') { if (!a.run) return null; K = keys(a.text || (await eye.blind('get')).skills[a.name]?.text || ''); }
  else if (name === 'run_macro' || name === 'run_macros') { K = []; for (const n of (a.names || [a.name]).slice(0, 30)) { const r = await room.ask({ do: 'read', name: n }, key); if (r.r?.text) K.push(...keys(r.r.text, name === 'run_macro' ? a.times : 1)); } }
  else return null;
  const home = K.includes('HOME'); if (!home && !K.includes('A')) return null;
  let v = null; if (await eye.awake()) { v = await eye.query('guard', {}, 20000); if (v.e) v = null; }
  if (!v && !home && await eye.blind('away')) return NG + '画面が見えないまま、HOMEの後に決定を押すことはできません。先に画面のページを開いてください';
  const why = guard(K, v); if (why) return why;
  if (home && !v) await eye.blind('away', true); else if (v && !v.flat) await eye.blind('away', false);
  return null;
}

/* ---- 歩く。{ ok, pos, … } か { ok:false, why } を返す */
export async function walk(C, to, o = {}) {
  const { ask, play, stop, wait, end } = C, near = o.near || 0.4, t00 = Date.now(), log = o.log || [];
  let late = 0.4, sends = 0, lost = 0, err = 0, pulse = 0, gain = 1, slow = 0, r = null, stuck = false, lead = null, first = true, gates = 0;
  const bail = async (why, q) => { await stop(); return { ok: false, why, more: why.startsWith('まだ途中') || undefined, pos: q?.pos, left: q?.d === undefined ? undefined : Math.round(q.d), way: log.slice(-8) }; };
  // 地図が消えたとき。植えたり着替えたりの動きが終わって、また歩けるまで待つ
  const back = async q => { await stop(); const w = await wait('歩ける|文の途中|文の終わり|選択肢', Math.max(1, Math.min(18, (end - Date.now()) / 1000)), 3); lost = 0; return w.ok && w.what === '歩ける' ? null : bail(w.ok ? `${w.what}の画面が出ています` : '地図が見えなくなりました', { ...q, pos: null }); };
  walk: for (;;) {
    if (Date.now() > end) return bail('まだ途中です。もう一度呼ぶと続きを歩きます', r);
    r = await ask('plan', { to, start: first, stuck, lead, calm: o.calm, thin: !o.inside && gates < 4, flowers: o.flowers }); first = stuck = false; lead = null;
    if (r.e) { if (++lost > 6) return bail(r.e, r); await sleep(0.3); first = sends === 0; continue; }
    if (r.lost) { if (++lost > 3) { const b = await back(r); if (b) return b; } await sleep(0.3); first = sends === 0; continue; }
    if (r.fail) return bail(r.fail, r);
    lost = 0; if (r.d < near) break;
    if (r.gate) { gates++; const g = await cross(C, r.gate, log); if (!g.ok) return bail(g.why, g); first = true; continue; }         // 1マス幅の橋や道
    if (r.d < 2.3) {                                      // 着く直前だけ、少しずつ合わせる
      pulse++; if (o.near && o.near < 0.3 && pulse > 5 && r.d < 0.36) break; if (pulse > (o.near ? 9 : 14)) { if (r.d < (o.near ? 0.45 : 1.1)) break; return bail('あと少しの所で進めません', r); }
      const a0 = r.pos, vx = to[0] - a0[0], vy = to[1] - a0[1], side = pulse > 4 && slow > 1 && r.legs[0], [x, y] = side ? r.legs[0] : [vx / r.d, -vy / r.d];       // ふつうは、まっすぐ寄せる。動けないときだけ、よける道で
      const p = await play(`l(${Math.round(x * 72)},${Math.round(y * 72)}) ${Math.max(0.07, Math.min(0.4, r.d / 5.5 * gain)).toFixed(2)}`); if (p.e && ++err > 3) return bail(p.e, r);
      await sleep(0.55 + late); let q = await ask('track'); for (let k = 0; k < 4 && q.moved > 0.12; k++) { await sleep(0.2); q = await ask('track'); }      // 止まるまで待つ
      if (q.pos) { const m = hyp(q.pos[0] - a0[0], q.pos[1] - a0[1]); if (m < 0.12) { slow++; if (r.d > 0.9 && slow > 1) stuck = true; } else slow = 0; gain = Math.max(0.35, Math.min(2.2, gain * Math.max(0.55, Math.min(1.6, r.d / Math.max(0.15, m))))); }     // 動いた量を見て、次の強さを決める
      continue;
    }
    const V = r.v, L = r.legs.slice(0, 14), T = [];
    L.forEach(([x, y, l, run], i) => { const tail = i === L.length - 1 ? 0.7 : 0, k = `l(${Math.round(x * 100)},${Math.round(y * 100)})`; l = Math.max(0.2, l - tail);
      const stopping = i === L.length - 1; if (run && l > 4) { const f = stopping ? l - 1.5 : l - 0.6; T.push([`${k}+B`, f / V.r, f, 1]); l -= f; } T.push([k, l / V.w, l, 0]); });
    const text = T.map(([k, t]) => `${k} ${Math.max(0.05, Math.min(30, t)).toFixed(2)}`).join('\n'), t0 = Date.now(), p = await play(text), t1 = Date.now();
    if (p.e) { if (++err > 3) return bail(p.e, r); await sleep(0.4); continue; }
    err = 0; sends++; late = late * 0.6 + Math.min(1.2, (t1 - t0) / 1000) * 0.4; log.push(`${r.pos.map(Math.round)}→${L.length}本`);
    const sent = (t0 + t1) / 2, total = T.reduce((n, x) => n + x[1], 0), should = t => { let n = 0; for (const [, d, l] of T) { if (t <= d) return n + l * Math.max(0, t) / d; t -= d; n += l; } return n; };
    let m0 = null;
    for (;;) {
      await sleep(0.12); const q = await ask('track'), now = Date.now(), el = (now - sent) / 1000 - 0.15; r = q;
      if (q.e || q.lost) { if (++lost > 10) { if (q.e) return bail(q.e, q); const b = await back(q); if (b) return b; first = true; continue walk; } await sleep(0.2); continue; }
      lost = 0; if (now > end) return bail('まだ途中です。もう一度呼ぶと続きを歩きます', q);
      const still = q.over > 0.4 && q.moved < 0.55 * q.over; if (el > total + 0.3) { stuck = q.s < 0.6 * should(total) && q.d > 1; await sleep(stuck ? 0 : 0.25); continue walk; }                        // 送った分が終わった
      if (el > 0.75 + late && still && el < total - 0.1) { stuck = true; continue walk; }      // 当たっている
      const run = T[0][3];
      if (T[0][1] > 2 && el > 0.8 && el < T[0][1] - 0.2 && q.leg === 0) { if (!m0) m0 = [now, q.s]; else if (now - m0[0] > 1000) { ask('speed', { run, v: (q.s - m0[1]) / (now - m0[0]) * 1000 }); m0 = [now, q.s]; } }     // 本当の速さを覚える
      const gap = q.s - should(el), v = V[run ? 'r' : 'w'];
      if (el > 0.5 && q.over > 0.3 && !still && (q.off > 0.75 || Math.abs(gap) > 1 && q.corner < 6 && q.corner > v * (late + 0.2))) { const l = v * (late + 0.12); lead = [q.dir[0] * l, -q.dir[1] * l]; continue walk; }
    }
  }
  await stop(); return { ok: true, pos: r.pos, sends, seconds: +((Date.now() - t00) / 1000).toFixed(1), late: +late.toFixed(2) };
}
// 1マス幅の所。入口のまん中に立ち、まっすぐ押し続ける。入れなければ、左右に少しずらしてやり直す
async function cross(C, g, log) {
  const { ask, play, stop, end } = C, [dx, dy] = g.dir;
  if (!g.in) { const w = await walk(C, g.at, { near: 0.24, inside: true, log }); if (!w.ok) return w; }
  const goal = p => (g.to[0] - p[0]) * dx + (g.to[1] - p[1]) * dy;      // 出口まで、あと何マス
  const move = (x, y, t, k = 100) => play(`l(${Math.round(x * k)},${Math.round(-y * k)}) ${t.toFixed(2)}`);
  let q = await ask('see'), side = 0; if (!q.pos) return { ok: false, why: '地図が見えなくなりました' };
  for (let i = 0; i < 12; i++) {
    if (Date.now() > end) { await stop(); return { ok: false, why: 'まだ途中です。もう一度呼ぶと続きを歩きます', pos: q.pos }; }
    const left = goal(q.pos); if (left < 0.6) { log.push('橋を渡った'); return { ok: true, pos: q.pos }; }
    const p = await move(dx, dy, (left + 1) / 3.65); if (p.e) return { ok: false, why: p.e, pos: q.pos };
    const t = Date.now(), at = q.pos; let last = at, same = 0;
    while (Date.now() - t < (left + 1) / 3.65 * 1000 + 700) { await sleep(0.2); const n = await ask('see'); if (!n.pos) continue; same = hyp(n.pos[0] - last[0], n.pos[1] - last[1]) < 0.08 ? same + 1 : 0; last = n.pos; q = n; if (goal(n.pos) < 0.6 || same >= 4 && Date.now() - t > 1100) break; }
    await stop(); if (goal(q.pos) < 0.6) continue;
    if (goal(at) - goal(q.pos) < 0.5) {                    // 進めなかった。まん中とのずれを直し、次は左右へ広げていく
      const off = dx ? g.to[1] - q.pos[1] : g.to[0] - q.pos[0], s = Math.abs(off) > 0.15 && side < 2 ? off : (side % 2 ? 1 : -1) * (0.3 + side * 0.12); side++;
      await move(-dx, -dy, 0.12, 80); await sleep(0.4); await move(dx ? 0 : Math.sign(s), dx ? Math.sign(s) : 0, Math.max(0.07, Math.min(0.3, Math.abs(s) / 4)), 72); await sleep(0.7); q = await ask('see'); if (!q.pos) return { ok: false, why: '地図が見えなくなりました' };
    }
  }
  return { ok: false, why: '1マス幅の所を通れません', pos: q.pos };
}

/* ---- 石畳をまとめて敷く、消す。工事の種類は、人かClaudeが先に選んでおく */
export function strips(bad, box, max = 22) {          // 直すマスを、まっすぐな列に分ける
  const [x0, y0, x1, y1] = box, wide = x1 - x0 >= y1 - y0, S = new Set(bad.map(c => c.join())), out = [];
  const go = (a0, a1, b0, b1, at) => { for (let b = b0; b <= b1; b++) for (let a = a0; a <= a1; a++) if (S.has(at(a, b).join())) { let n = 1; while (n < max && a + n <= a1 && S.has(at(a + n, b).join())) n++; out.push({ at: at(a, b), n, d: wide ? [1, 0] : [0, 1] }); a += n - 1; } };
  wide ? go(x0, x1, y0, y1, (a, b) => [a, b]) : go(y0, y1, x0, x1, (a, b) => [b, a]);
  return out;
}
const OFF = 0.2;          // 本物の島では、マスのまん中が横に0.2ずれている
const stands = s => { const e = s.d.map((v, i) => s.at[i] + v * (s.n - 1)), L = [[s.at.map((v, i) => v - s.d[i] + .5), s.d], [e.map((v, i) => v + s.d[i] + .5), s.d.map(v => -v)]]; if (s.n === 1) for (const k of [1, -1]) L.push([[s.at[0] + .5 - s.d[1] * k, s.at[1] + .5 - s.d[0] * k], [s.d[1] * k, s.d[0] * k]]); return L.map(([p, d]) => [[p[0] + OFF, p[1]], d]); };
export async function pave(C, a) {
  const { ask, play, stop, eye, end } = C, B = [Math.min(a.from[0], a.to[0]), Math.min(a.from[1], a.to[1]), Math.max(a.from[0], a.to[0]), Math.max(a.from[1], a.to[1])].map(Math.floor);
  if (B[2] - B[0] > 47 || B[3] - B[1] > 47 || (B[2] - B[0] + 1) * (B[3] - B[1] + 1) > 400 || B[0] < 1 || B[1] < 1 || B[2] > 126 || B[3] > 102) return { ok: false, why: '1回に400マス、長さ48マスまでにしてください' };
  const W = !!a.water, mark = W ? '~' : ':', no = W ? 'h*|o=' : 'h~*|o=', id = `${B}${a.erase ? '-' : '+'}${mark}`; let s = await eye.blind('job', { k: 'pave' }); if (!s || s.id !== id || Date.now() - s.t > 600000) s = { id, round: 0, had: 0, did: 0, t0: Date.now() };
  const keep = () => eye.blind('job', { k: 'pave', v: { ...s, t: Date.now() } }), more = async () => { await keep(); return { ok: false, more: true, why: 'まだ途中です。同じ内容でもう一度呼ぶと続きをします', done: s.did, left: s.todo?.length }; };
  const all = (B[2] - B[0] + 1) * (B[3] - B[1] + 1), read = async () => { const r = await ask('part', { box: B, raw: true }); return r.e ? r : { pos: r.pos, craft: r.craft, L: r.rows.flatMap((l, j) => [...l].map((c, i) => [B[0] + i, B[1] + j, c])) }; };
  for (;;) {
    if (!s.todo) {                                        // 地図を新しく見て、まだの所を探す。ピンの下は見えないので、少しよける
      if (!s.fresh) { await ask('part', { box: B, clear: true }); s.fresh = 1; }
      let r = await read(); for (let i = 0; i < 8 && !r.e && !r.craft; i++) { await sleep(0.5); r = await read(); } if (r.e) return { ok: false, why: r.e };       // 敷いた直後は、印が少しの間消える
      if (!r.craft) return { ok: false, why: '島クリエイターの工事中ではありません。工事を始めて、敷く種類を選んでから呼んでください' };
      const xm = (B[0] + B[2]) / 2, L = [[xm, B[1] - 3], [B[2] + 9, B[3]], [B[0] - 8, B[3]]].filter(p => r.L.some(c => c[2] === '?')).sort((p, q) => hyp(p[0] - r.pos[0], p[1] - r.pos[1]) - hyp(q[0] - r.pos[0], q[1] - r.pos[1]));
      for (const p of L) { if (!r.L.some(c => c[2] === '?')) break; const w = await walk(C, p, { near: 1.2, calm: true }); if (w.more) return more(); await sleep(0.3); r = await read(); if (r.e) return { ok: false, why: r.e }; }
      const hid = r.L.filter(c => c[2] === '?').length, rock = r.L.filter(c => no.includes(c[2])).map(c => c.slice(0, 2)), bad = r.L.filter(c => c[2] !== '?' && !no.includes(c[2]) && (c[2] === mark) === !!a.erase).map(c => c.slice(0, 2));
      const ring = async () => { const q = await ask('part', { box: [B[0] - 1, B[1] - 1, B[2] + 1, B[3] + 1] }), L = []; (q.rows || []).forEach((l, j) => [...l].forEach((c, i) => { if (c === mark && (!i || !j || i > B[2] - B[0] + 1 || j > B[3] - B[1] + 1)) L.push([B[0] - 1 + i, B[1] - 1 + j]); })); return L; };
      if (!s.round) { s.first = bad.length; s.ring = (await ring()).map(String); }
      if (!bad.length) { const over = (await ring()).filter(c => !s.ring.includes(String(c))); await eye.blind('job', { k: 'pave', v: null }); return { ok: !hid, over: over.length ? over : undefined, cells: all, worked: s.first, checks: s.round + 1, hidden: hid || undefined, blocked: rock.length ? rock.slice(0, 20) : undefined, seconds: Math.round((Date.now() - s.t0) / 1000) }; }
      if (s.round && bad.length >= s.had && ++s.same > 1 || s.round > 7) { await eye.blind('job', { k: 'pave', v: null }); return { ok: false, why: '何度やっても変わらない所があります。写真で見てください', cells: bad.slice(0, 30), left: bad.length }; }
      s.had = bad.length; s.same ||= 0; s.round++; s.todo = strips(bad, B, W ? 1 : 22); await keep();
    }
    while (s.todo.length) {
      const q = await ask('see'); if (!q.pos) { const w = await C.wait('歩ける', 12, 3); if (!w.ok) return { ok: false, why: '地図が見えなくなりました' }; continue; }
      let best = null; s.todo.forEach((x, i) => stands(x).forEach(([p, d]) => { const c = hyp(p[0] - q.pos[0], p[1] - q.pos[1]) + (x.miss || 0) * 8 + (x.no?.includes(d.join()) ? 99 : 0); if (!best || c < best.c) best = { c, x, i, p, d }; }));
      if (best.c >= 99) { s.todo.splice(best.i, 1); continue; }
      const need = best.x.n * (W ? 3 : 1.8) + 3 + best.c / 3; if (Date.now() + need * 1000 > end && Date.now() > end - 42000) return more();
      const w = await walk(C, best.p, { near: 0.2, calm: true }); if (w.more) return more(); if (!w.ok) { best.x.no = [...(best.x.no || []), best.d.join()]; continue; }
      const l = `l(${best.d[0] * 100},${-best.d[1] * 100})`, n = best.x.n, k = best.d[0] ? 0 : 1, sg = best.d[k], last = best.p[k] + sg * n, N = Math.ceil((n - 1) / 0.42) + 1;      // 多めに送り、最後のマスを敷いたら止める。はみ出さない
      const p = await play(`${l} 0.05\nwait 0.25\n` + (n > 1 ? `repeat ${N}\n${l}+A 0.12\n${l} 0.75\nend` : `${l}+A 0.12\nwait 0.85`)); if (p.e) return { ok: false, why: p.e };
      const t = Date.now() + (0.3 + (n > 1 ? N * 0.87 : 0.97)) * 1000 + 350; if (n === 1) await sleep(W ? 2.6 : 1.6);
      else { let u = null, u2 = 9, since = Date.now(); while (Date.now() < t) { await sleep(0.1); const r = await ask('see'); if (!r.pos) continue; const left = (last - r.pos[k]) * sg; u2 = left; if (left < 1.65) break; if (u === null || Math.abs(left - u) > 0.25) { u = left; since = Date.now(); } else if (Date.now() - since > 5000) break; } await stop(); await sleep(0.45);
        const r = await ask('see'); if (r.pos && u2 < 1.65 && (last - r.pos[k]) * sg >= 1) {              // 最後の1マスは、手前のまん中に立ってから1回だけ押す
          const q = best.p.map((v, i) => i === k ? last - sg : v), w = await walk(C, q, { near: 0.24, calm: true }); if (w.ok) { await play(`${l} 0.05\nwait 0.25\n${l}+A 0.12\nwait 0.85`); await sleep(1.6); } } }
      s.did += n; s.todo.splice(best.i, 1); await keep();
    }
    s.todo = null; s.fresh = 0; await keep(); if (Date.now() > end - 6000) return more();
  }
}

/* ---- 日付を変えて、1周を続ける。頼む→セーブ→30日→確認→セーブ→29日 */
const STEPS = (days, o) => [...(o.ask?.length ? ['行く', '座る', '頼む', '外へ'] : []), ...days.flatMap((d, i) => ['セーブ', '時刻の画面', `日付 ${d}`, '始める', '会話', ...(o.house && !i ? ['確認'] : [])]), ...(o.end === false ? [] : ['セーブ'])];
const OPEN = 'HOME 0.15; wait 2; X 0.12; wait 1.5; A 0.12; wait 5; DOWN 0.12; wait 0.4; repeat 8; RIGHT 0.12; wait 0.3; end; wait 0.3; A 0.12; wait 2; l(0,-100) 2.5; wait 0.6; RIGHT 0.12; wait 0.6; repeat 5; DOWN 0.12; wait 0.35; end; wait 0.4; A 0.12';
const SIT = 'l(0,100) 0.5; wait 0.3; l(-100,0) 0.65; wait 0.3; l(0,100) 1; wait 0.5; l(100,0) 0.8', OUT = 'wait 0.5; l(0,-100) 0.6; wait 0.3; l(100,0) 0.74; wait 0.4';
export async function lap(C, a, T) {
  const { ask, play, eye, end } = C, now = japan();
  if (a.stop) { await eye.blind('job', { k: 'lap', v: null }); return { ok: true, note: 'この1周をやめました' }; }
  let s = await eye.blind('job', { k: 'lap' }); if (s && Date.now() - s.t > 1200000) s = null;
  if (a.days) {
    const D = a.days; if (!Array.isArray(D) || !D.length || D.length > 4 || !D.every(d => d === 'auto' || Number.isInteger(d) && d >= 1 && d <= 30)) return { ok: false, why: 'days は [30, 29] のように、1〜30の日か "auto" で書いてください。31日には変えられません' };
    if (s && !a.again) return { ok: false, why: '前の1周が途中です。何も書かずに呼ぶと続きをします。やめるなら stop', step: s.L[s.i] };
    s = { L: STEPS(D, { ask: a.ask, house: a.house, end: a.save }), i: 0, ask: a.ask || [], house: a.house || null, said: [], t0: Date.now() };
  }
  if (!s) return { ok: false, why: '進めている1周はありません。days を書いて始めてください' };
  const keep = () => eye.blind('job', { k: 'lap', v: { ...s, t: Date.now() } }), left = () => (end - Date.now()) / 1000;
  const more = async x => { await keep(); return { ok: false, more: true, step: s.L[s.i], n: `${s.i + 1}/${s.L.length}`, why: 'まだ途中です。何も書かずにもう一度呼ぶと続きをします', ...x }; };
  const fail = async (why, x) => { await C.stop(); await keep(); return { ok: false, step: s.L[s.i], why, said: s.said.slice(-6), ...x }; };
  const send = async (text, sec) => { const p = await play(text); if (p.e) return p.e; s.sent = Date.now() + sec * 1000; await keep(); return null; };
  const ran = async () => { const d = (s.sent - Date.now()) / 1000; if (d > left()) { await sleep(Math.max(0, left())); return false; } await sleep(Math.max(0, d)); return true; };      // 送った手順が終わるまで待つ
  const look = async (ok, max) => { const lim = (s.sent || 0) + max * 1000; for (;;) { const v = await ask('guard', {}, 20000); if (!v.e && ok(v)) return v; if (Date.now() > lim) return null; if (left() < 1) return 0; await sleep(0.5); } };
  const next = async () => { s.i++; s.sent = 0; s.k = 0; await keep(); };
  for (; s.i < s.L.length;) {
    if (left() < 3) return more();
    const [name, arg] = s.L[s.i].split(' ');
    if (name === '行く') { const w = await T.enter('案内所'); if (w.more || !w.ok && w.why?.startsWith('まだ')) return more(); if (!w.ok) return fail(w.why || w.note || '案内所に入れません'); await next(); }
    else if (name === '座る') { if (!s.sent) { const e = await send(SIT, 3.9 + 5); if (e) return fail(e); } if (!await ran()) return more(); const w = await C.wait('文が止まる', 12, 3); if (!['文の終わり', '選択肢'].includes(w.what)) return fail('たぬきちの前に座れませんでした', { what: w.what }); await next(); }
    else if (name === '頼む') {
      const r = await T.talk(14); if (r.e) return fail(r.e); s.said.push(...(r.said || []));
      if (r.choice) { const w = s.ask[s.k || 0]; if (!w) return fail('選ぶものが、頼まれた一覧にありません', { choice: r.choice }); const c = await T.pick(w); if (!c.ok) return fail(`「${w}」が選べません`, { choice: r.choice }); s.k = (s.k || 0) + 1; await sleep(0.8); await keep(); }
      else if (r.end) { if ((s.k || 0) < s.ask.length) return fail('頼み終わる前に、会話が終わりました'); await next(); } }
    else if (name === '外へ') { if (!s.sent) { const e = await send(OUT, 3.6 + 1.5); if (e) return fail(e); } if (!await ran()) return more(); const w = await T.leave(); if (!w.ok) return fail(w.note || '外に出られません'); await next(); }
    else if (name === 'セーブ') {                           // 記録が終わったと読めるまで、先へ進まない
      if (!s.sent) { const v = await ask('see'); if (v.what !== '歩ける') { if (v.what === 'ふつう' && !s.k) { s.k = 1; await sleep(2); continue; } if (v.what !== 'ふつう') return fail('会話や読み込みの途中なので、セーブできません', { what: v.what }); } const e = await send('MINUS 0.2; wait 3; A 0.12; wait 1.5; A 0.12', 6); if (e) return fail(e); }
      if (!await ran()) return more(); let ok = 0;
      while (!ok && Date.now() < s.sent + 50000 && left() > 2) { const v = await ask('see', { text: true }, 45000); if (JSON.stringify(v.text || '').replace(/\s/g, '').includes('記録が終わりました')) ok = 1; else await sleep(0.8); }
      if (!ok) { if (Date.now() < s.sent + 50000) return more(); return fail('セーブが終わったことを確かめられません。ソフトは終了していません'); } await next(); }
    else if (name === '時刻の画面') { if (!s.sent) { const e = await send(OPEN, 23.5); if (e) return fail(e); } if (!await ran()) return more(); const v = await look(v => v.kind === 'clock' && v.net !== null, 12); if (v === 0) return more(); if (!v) return fail('日付と時刻の画面が開けません'); await next(); }
    else if (name === '日付') { const r = await setDay(C, arg, s, keep); if (r === 0) return more(); if (r !== true) return fail(r); await eye.blind('job', { k: 'lap', v: s }); await next(); }
    else if (name === '始める') {
      if (!s.sent) { const e = await send(`HOME 0.15; wait 2; A 0.12; wait 2.5; A 0.12; wait 46; A 0.12`, 51); if (e) return fail(e); }
      if (!await ran()) return more(); const w = await C.wait('歩ける|文の途中|文の終わり|選択肢', Math.max(1, Math.min(18, left() - 1)), 6); if (!w.ok) { if (Date.now() < s.sent + 110000) { if (Date.now() > s.sent + 14000 && (s.k || 0) < 4) { s.k = (s.k || 0) + 1; await play('A 0.12'); await keep(); } if (left() > 8) continue; return more(); } return fail('あつ森が始まったか分かりません', { what: w.what }); } await next(); }
    else if (name === '会話') {                             // 朝の放送など。歩けるようになるまで読んで進める。選ぶ所では止まる
      const w = await C.wait('歩ける|文の終わり|選択肢', Math.max(1, Math.min(18, left() - 1)), 12);
      if (w.what === '選択肢' && w.ok) { const v = await ask('see', { text: true }, 45000); return fail('選ぶ所が出ました。choose で選んでから、もう一度呼んでください', { choice: v.choice?.map?.(x => x.text) }); }
      if (w.ok && w.what === '歩ける') { await next(); continue; }
      s.sent ||= Date.now(); if (Date.now() > s.sent + 240000) return fail('会話が終わりません', { what: w.what });
      if (w.ok) { const r = await T.talk(8); if (r.said) s.said.push(...r.said.filter(x => typeof x === 'string')); } await keep(); }
    else if (name === '確認') {
      const [x, y] = s.house.map(Math.floor), v = await ask('part', { box: [Math.max(0, x - 4), Math.max(0, y - 5), x + 4, y + 1], raw: true }); if (v.e) return fail(v.e);
      const n = v.rows.join('').split('h').length - 1; if (n < 4) return fail('地図のその場所に、家の印が見えません。look で確かめてから、もう一度呼ぶと続きをします', { rows: v.rows, ...(s.k ? {} : {}) }) ; s.home = n; await next(); }
  }
  await eye.blind('job', { k: 'lap', v: null });
  return { ok: true, steps: s.L.length, house: s.house ? 'できていました' : undefined, said: s.said.slice(-8), minutes: Math.round((Date.now() - s.t0) / 6000) / 10, today: `${now[1]}/${now[2]}` };
}
// 日付だけを変える。読んで、変えて、もう一度読んで、合っているときだけ決定する。true、理由、0（時間切れ）のどれかを返す
async function setDay(C, arg, s, keep) {
  const { ask, play, end } = C, view = async (kind, n = 14) => { for (let i = 0; i < n; i++) { const v = await ask('guard', {}, 20000); if (v.kind === kind && (kind !== 'date' || v.date)) return v; await sleep(0.4); } return null; }, go = async (t, w) => { const p = await play(t); await sleep(w); return p.e; };
  if (end - Date.now() < 24000) return 0;
  let v = await ask('guard', {}, 20000), e;
  if (arg === 'auto') {                                    // 本当の時刻に戻す。本当の日付が31日のとき、もうすぐ31日のときは戻さない
    if (badDay(japan())) return '本当の日付が12月31日なので、インターネットの時刻には戻しません';
    if (v.kind === 'date') { if (e = await go('B 0.12', 1.2)) return e; v = await view('clock'); }
    if (v?.kind !== 'clock') return '日付と時刻の画面ではありません';
    if (!v.net) { if (e = await go('UP 0.12; wait 0.3; UP 0.12; wait 0.3; A 0.12', 2.5)) return e; v = await view('clock'); }
    for (let i = 0; i < 8 && v && !(v.net && v.now); i++) { await sleep(0.6); v = await view('clock'); }
    return v?.net && v.now && !badDay(v.now) ? true : '本当の時刻に戻ったか確かめられません';
  }
  const want = +arg;
  if (v.kind === 'clock') {
    if (v.net) { if (e = await go('A 0.12', 1.4)) return e; v = await view('clock'); if (!v || v.net) return 'インターネットの時刻をオフにできません'; }
    if (e = await go('DOWN 0.12; wait 0.4; DOWN 0.12; wait 0.5; A 0.12', 2.4)) return e; v = await view('date'); s.at = 0;
  }
  if (v?.kind !== 'date' || !v.date) return '日付を読めません。決定は押していません';
  const [Y, M, d, h] = v.date; if (Math.abs(want - d) > 12) return `今の画面は${M}月${d}日です。${want}日まで遠いので、変えていません`;
  const step = (n, a, b) => n ? `repeat ${Math.abs(n)}; ${n > 0 ? a : b} 0.12; wait 0.35; end` : '', H = h < 6 || h >= 18 ? 10 : h;       // 夜は0時をまたぐ心配があるので、朝10時にする
  const at = s.at || 0, right = n => n > 0 ? `repeat ${n}; RIGHT 0.12; wait 0.35; end` : '';
  if (at > 2) return '日付の途中で止まっていました。もう一度、時刻の画面から始めてください';
  const t = [right(2 - at), step(want - d, 'UP', 'DOWN'), H !== h ? right(1) : '', step(H - h, 'UP', 'DOWN'), right(H !== h ? 2 : 3)].filter(Boolean).join('; ');
  s.at = 5; await keep(); if (e = await go(t, 0.6 + (6 + Math.abs(want - d) + Math.abs(H - h)) * 0.47)) return e;
  v = await view('date'); if (!v) return '日付を読めません。決定は押していません';
  await sleep(0.4); const w = await view('date'), same = w && v.date.join() === w.date.join() || w && v.date.slice(0, 4).join() === w.date.slice(0, 4).join();
  if (!same || w.date[0] !== Y || w.date[1] !== M || w.date[2] !== want || w.date[3] !== H || badDay(w.date)) return `${want}日${H}時になりませんでした（画面は${w ? w.date.join('/') : '読めません'}）。決定は押していません`;
  if (e = await go('A 0.12', 1.6)) return e; v = await view('clock'); s.at = 0;
  return v && !v.net && v.now && v.now[2] === want && !badDay(v.now) ? true : '決定のあと、日付を確かめられません';
}

/* ---- 家を置く前の確認。いちばん近い家との距離と、まわりの様子 */
export function around(rows, from, pos) {
  const H = []; rows.forEach((l, j) => [...l].forEach((c, i) => { if (c === 'h') H.push([from[0] + i + .5, from[1] + j + .5]); }));
  const G = []; for (const h of H) { const g = G.filter(q => q.some(p => Math.max(Math.abs(p[0] - h[0]), Math.abs(p[1] - h[1])) <= 1.01)); if (!g.length) G.push([h]); else { g[0].push(h); for (const x of g.slice(1)) { g[0].push(...x); G.splice(G.indexOf(x), 1); } } }
  return G.filter(q => q.length >= 6).map(q => { const x = q.reduce((n, p) => n + p[0], 0) / q.length, y = q.reduce((n, p) => n + p[1], 0) / q.length; return { at: [R2(x), R2(y)], away: Math.round(hyp(x - pos[0], y - pos[1])), side: `${Math.abs(x - pos[0]) < 1.5 ? '' : x < pos[0] ? '左' : '右'}${Math.abs(y - pos[1]) < 1.5 ? '' : y < pos[1] ? '上' : '下'}` || 'ここ' }; }).sort((p, q) => p.away - q.away);
}
