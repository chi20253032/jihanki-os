// 中継所。Claude ──MCP──▶ ここ ──WebSocket──▶ 自販機のPico（つなぐのは、いつもPicoから）
// ・合言葉はどこにも保存しない。命令ごとに、合言葉で署名してPicoへ渡す。Picoは署名が合うものだけを動かす
// ・緊急停止の解除、設定、商品を出すことは、ここには用意していない
import { DurableObject } from 'cloudflare:workers';

const KEY = /^[0-9a-f]{48}$/, ROOM = /^[0-9a-f]{64}$/;
const WAIT = 15000;                 // Picoの返事を待つ時間
const enc = new TextEncoder();
const hex = b => [...new Uint8Array(b)].map(x => x.toString(16).padStart(2, '0')).join('');
const sha = async s => hex(await crypto.subtle.digest('SHA-256', enc.encode(s)));
const mac = async (k, s) => hex(await crypto.subtle.sign('HMAC', await crypto.subtle.importKey('raw', enc.encode(k), { name: 'HMAC', hash: 'SHA-256' }, false, ['sign']), enc.encode(s)));

const LANG = `1行に1手順。
A 0.1 … Aを0.1秒押してはなす / L+A 0.2 … 同時に押す / wait 1 … 1秒待つ
l(100,0) 2 … 左スティックを右へ2秒（横,たて。-100〜100、上が＋）。r(x,y) は右スティック。l(0,100)+B 1 のようにボタンと一緒でもよい
hold L … 押したままにする / free L、free … はなす
repeat 5 〜 end … くり返す（入れ子は4つまで）。中身は1回分だけ数え、全部で2000手順まで
need 30 0.1 … 最後にボタンを押してから、強さ30以上（1〜100）で0.1秒以上の振動がSwitchから来ていなければ、そこで止まる。avoid 60 … 来ていたら止まる。待ったあとの行に書く。どの場面でどんな振動が来るかは vibrations で先に調べる / # から後ろはメモ。「;」で区切れば1行でも書ける
ボタン: A B X Y L R ZL ZR PLUS MINUS LS RS UP DOWN LEFT RIGHT（HOMEとCAPTUREは、アプリで許したときだけ）
時間は1手順0.02〜60秒、全部で2時間まで。`;
const NOTE = 'ゲームの画面は見えない。結果は、人に聞いて確かめること。';
const tool = (name, description, properties = {}, required = [], read = false) => ({ name, description, inputSchema: { type: 'object', properties, required, additionalProperties: false }, annotations: { readOnlyHint: read, destructiveHint: false, idempotentHint: read, openWorldHint: false } });
const times = { type: 'integer', minimum: 1, maximum: 1000, description: 'くり返す回数。書かなければ1回' };
const text = { type: 'string', maxLength: 8000, description: 'マクロの言葉で書いた手順' };
const names = { type: 'array', minItems: 1, maxItems: 30, items: { type: 'string', maxLength: 20 }, description: 'マクロの名前' };
const TOOLS = [
  tool('state', 'コントローラーの様子を見る。状態（つないでいません・操作できます・緊急停止）、Switchとの接続、いま動いているマクロと、このあと続くマクロ、途中で止まった場所、OSの版、頼んだ更新のようす、最近の履歴。操作の前に、まずこれを見る。Switchとつながっていれば、いつでも操作できる。切れているときに操作すると、最後につないだSwitchを呼んでから動かす。緊急停止は、人がアプリでしか解けない。', {}, [], true),
  tool('press', 'ボタンを押す、またはスティックをたおす。' + NOTE, { keys: { type: 'string', maxLength: 60, description: '例: A、L+A、l(0,100)（左スティックを上へ）' }, sec: { type: 'number', minimum: 0.02, maximum: 60, description: '押している秒数。書かなければ0.1' }, times, gap: { type: 'number', minimum: 0.02, maximum: 60, description: '回数が2以上のとき、間の秒数' } }, ['keys']),
  tool('play', '手順をその場で1つ動かす（保存しない）。すぐに返事が来て、操作はそのあと続く。進み具合は state で見る。' + NOTE + '\n' + LANG, { text, times }, ['text']),
  tool('try_macro', '手順を動かさずに確かめる。書きまちがいと、かかる秒数が分かる。\n' + LANG, { text }, ['text'], true),
  tool('save_macro', '手順に名前を付けて自販機に保存する。同じ名前なら上書き。保存しても動かない。\n' + LANG, { name: { type: 'string', maxLength: 20 }, text, times }, ['name', 'text']),
  tool('list_macros', '保存してあるマクロの名前と時間の一覧。中身は read_macro で見る。', {}, [], true),
  tool('read_macro', '保存してあるマクロ1つの中身を見る。', { name: { type: 'string', maxLength: 20 } }, ['name'], true),
  tool('delete_macros', 'マクロを消す。元に戻せない。人が作ったものや、人に頼まれていないものは消さない。', { names }, ['names']),
  tool('run_macro', '保存したマクロを動かす。初めてのマクロは、まず1回だけにして、人に結果を聞く。' + NOTE, { name: { type: 'string', maxLength: 20 }, times }, ['name']),
  tool('run_macros', '保存したマクロを、書いた順に続けて最後まで動かす。1つでも途中で止まると、そこでやめる。1つずつ試して、人にうまくいったと聞いたものだけにする。' + NOTE, { names }, ['names']),
  tool('vibrations', 'Switchから来た振動の記録（新しい48回分）。1つは [番号, 何ミリ秒前, 長さ（ミリ秒）, 強さ（0〜100）, 高い音の番号, 低い音の番号]。from に前に見た最後の番号 n を入れると、その後の分だけ返す。', { from: { type: 'integer', minimum: 0 } }, [], true),
  tool('update', '自販機のOSを、新しい版があれば更新する。入るのは正しい署名の版だけ。人に頼まれたときだけ使う。マクロや販売の途中は断られる。再起動するので、数分つながらなくなる。5分ほど待って state で結果を見る。'),
  tool('halt', '動いているマクロをやめて、ボタンを全部はなす。'),
  tool('emergency_stop', '緊急停止。すぐに全部はなして、人がアプリで解除するまで何も受け付けなくする。人に「止めて」と強く言われたとき、危ないと思ったときに使う。'),
];
const DO = { state: 'state', press: 'press', play: 'play', try_macro: 'try', save_macro: 'save', list_macros: 'macros', read_macro: 'read', delete_macros: 'delete', run_macros: 'run', vibrations: 'felt', update: 'update', run_macro: 'run', halt: 'halt', emergency_stop: 'stop' };
const VERS = ['2025-11-25', '2025-06-18', '2025-03-26', '2024-11-05'];

async function rpc(m, room, key) {
  const ok = result => ({ jsonrpc: '2.0', id: m.id, result }), bad = (code, message) => ({ jsonrpc: '2.0', id: m.id ?? null, error: { code, message } });
  if (!m || m.jsonrpc !== '2.0' || typeof m.method !== 'string') return bad(-32600, 'Invalid Request');
  if (m.id === undefined) return null;                // 知らせだけ。返事はいらない
  const p = m.params || {};
  if (m.method === 'initialize') return ok({ protocolVersion: VERS.includes(p.protocolVersion) ? p.protocolVersion : VERS[1], capabilities: { tools: {} }, serverInfo: { name: 'jihanki-controller', title: 'おうち自販機のコントローラー', version: '1.1.0' }, instructions: '家の自販機（Raspberry Pi Pico）が、Switchのコントローラーになる。' + NOTE + 'まず state を見る。長い手順は try_macro で確かめてから、短い動きで試し、人に結果を聞いてから回数を増やす。' });
  if (m.method === 'ping') return ok({});
  if (m.method === 'tools/list') return ok({ tools: TOOLS });
  if (m.method === 'tools/call') {
    if (!Object.hasOwn(DO, p.name)) return bad(-32602, 'その道具はありません');
    const r = await room.ask({ ...(p.arguments || {}), do: DO[p.name] }, key);
    return ok({ content: [{ type: 'text', text: r.e || JSON.stringify(r.r) }], isError: !!r.e });
  }
  return bad(-32601, 'Method not found');
}

export default {
  async fetch(req, env) {
    const [, kind, k = '', more] = new URL(req.url).pathname.split('/');
    const none = () => new Response('自販機の中継所です。動いています。', { status: kind ? 404 : 200, headers: { 'content-type': 'text/plain; charset=utf-8' } });
    if (more !== undefined) return none();
    const at = id => env.ROOM.get(env.ROOM.idFromName(id));
    if (kind === 'pico' && ROOM.test(k)) {
      if (req.headers.get('upgrade') !== 'websocket') return new Response('WebSocketでつないでください', { status: 426 });
      return at(k).fetch(req);
    }
    if (kind !== 'mcp' || !KEY.test(k)) return none();
    if (req.method === 'DELETE') return new Response(null, { status: 200 });
    if (req.method !== 'POST') return new Response(null, { status: 405, headers: { allow: 'POST' } });
    const s = await req.text();
    let b;
    try { if (s.length > 40000) throw 0; b = JSON.parse(s); } catch { return Response.json({ jsonrpc: '2.0', id: null, error: { code: -32700, message: 'Parse error' } }, { status: 400 }); }
    const room = at(await sha(k)), many = Array.isArray(b), out = [];
    for (const m of many ? b.slice(0, 10) : [b]) { const r = await rpc(m, room, k); if (r) out.push(r); }
    return out.length ? Response.json(many ? out : out[0]) : new Response(null, { status: 202 });
  },
};

export class Room extends DurableObject {
  constructor(ctx, env) {
    super(ctx, env);
    this.wait = new Map();
    ctx.setWebSocketAutoResponse(new WebSocketRequestResponsePair('ping', 'pong'));     // 眠ったまま答える。料金がかからない
  }
  async fetch(req) {
    const nonce = req.headers.get('x-nonce') || '';
    if (!/^[0-9a-f]{32}$/.test(nonce)) return new Response(null, { status: 400 });
    const [a, b] = Object.values(new WebSocketPair());
    for (const w of this.ctx.getWebSockets()) try { w.close(1000, 'new'); } catch { }     // 前のつながりは捨てる
    this.ctx.acceptWebSocket(b);
    b.serializeAttachment({ nonce, n: 0, at: Date.now() });
    return new Response(null, { status: 101, webSocket: a });
  }
  async ask(cmd, key) {
    const w = this.ctx.getWebSockets().filter(x => x.readyState === 1).sort((x, y) => y.deserializeAttachment().at - x.deserializeAttachment().at)[0];
    if (!w) return { e: '自販機がつながっていません。電源とWi-Fi、アプリの「Claudeとつなぐ」がオンかを見てください' };
    const s = w.deserializeAttachment(), n = ++s.n;
    w.serializeAttachment(s);       // 待つ前に番号を進める。同時に来ても重ならない
    const body = JSON.stringify({ ...cmd, t: Math.floor(Date.now() / 1000) }), sign = await mac(key, `${s.nonce}\n${n}\n${body}`);
    if (enc.encode(body).length > 25000) return { e: '長すぎます。短く分けて送ってください' };
    return new Promise(done => {
      const id = `${s.nonce}:${n}`, end = r => { clearTimeout(t); this.wait.delete(id); done(r); };
      const t = setTimeout(() => end({ e: '自販機から返事がありません。操作は、されたかもしれません。state で確かめてください' }), WAIT);
      this.wait.set(id, end);
      try { w.send(`${sign} ${n} ${body}`); } catch { end({ e: '自販機とのつながりが切れました。10秒ほど待って、もう一度試してください' }); }
    });
  }
  webSocketMessage(w, m) {
    if (typeof m !== 'string' || m.length > 60000) return;
    try { const r = JSON.parse(m); this.wait.get(`${w.deserializeAttachment().nonce}:${r.n}`)?.(typeof r.e === 'string' ? { e: r.e } : { r: r.r }); } catch { }
  }
  webSocketClose(w) { try { w.close(); } catch { } }
  webSocketError() { }
}
