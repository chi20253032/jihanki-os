// rp2350js に、フラッシュの読み書き(QMI直接モード)、番地の切り替え(ATRANS)、4MBの大きさを足す
import { RP2350 } from './node_modules/rp2350js/dist/esm/rp2350.js';
import { BasePeripheral } from './node_modules/rp2350js/dist/esm/peripherals/peripheral.js';
const SIZE = 4 << 20;
export const log = { atransMiss: 0, erase: 0, prog: 0, untrans: 0, ops: [] };
class QMI extends BasePeripheral {
  constructor(rp) { super(rp, 'QMI'); this.rp = rp; this.reset(); }
  reset() { this.r = new Uint32Array(64); for (let i = 0; i < 8; i++) this.r[(0x34 >> 2) + i] = (0x400 << 16) | ((i & 3) * 0x400); this.rx = []; this.tx = []; this.cs = false; this.cmd = []; this.csr = 0x01800000; this.we = false; }
  readUint32(o) {
    if (o === 0) { if (this.auto) { this.auto = false; this.end(); } return (this.csr & ~2 | 1 << 11 | (this.rx.length ? 0 : 1 << 16) | (this.rx.length >= 4 ? 1 << 18 : 0)) >>> 0; }
    if (o === 8) return this.rx.length ? this.rx.shift() : 0;
    return this.r[o >> 2];
  }
  writeUint32(o, v) {
    if (o === 0) { this.csr = v & ~0x1ffc02; const cs = !!(v & 4); if (cs && !this.cs) this.cmd = []; if (!cs && this.cs) { this.cs = true; this.drain(); this.end(); } this.cs = cs; this.drain(); return; }
    if (o === 4) { this.tx.push(v); this.drain(); return; }
    this.r[o >> 2] = v; if (o === 0x14 && (v & 0xffff) === 0xa0eb) this.cont = true;
  }
  drain() {
    if (!(this.csr & 1)) return;
    while (this.tx.length) { const v = this.tx.shift(), n = v >> 18 & 1 ? 2 : 1; let out = 0; for (let i = 0; i < n; i++) out |= this.byte(v >> (8 * i) & 255) << (8 * i); if (!(v >> 20 & 1)) this.rx.push(out); }
  }
  byte(b) {
    if (!this.cs) { if (!(this.csr & 0x40)) return 0xff; if (!this.auto) { this.auto = true; this.cmd = []; } }
    const c = this.cmd, n = c.length; c.push(b); if (!n) return 0xff;
    const a = (c[1] << 16 | c[2] << 8 | c[3]) >>> 0;
    switch (c[0]) { case 0x05: return this.we ? 2 : 0; case 0x35: return 2; case 0x9f: return [0xef, 0x40, 0x16][n - 1] ?? 0; case 0x03: return n > 3 ? this.rp.flash[a + n - 4 & SIZE - 1] : 0xff; case 0x0b: return n > 4 ? this.rp.flash[a + n - 5 & SIZE - 1] : 0xff; }
    return 0xff;
  }
  end() {
    if (this.cont) { if (this.cmd.length >= 2 && this.cmd.every(x => x === 0xff)) this.cont = false; else if (this.cmd.length && ![0xf5, 0xff].includes(this.cmd[0])) { log.ignored = (log.ignored || 0) + 1; } return; }
    const c = this.cmd, a = (c[1] << 16 | c[2] << 8 | c[3]) >>> 0, f = this.rp.flash;
    if (c[0] === 6) this.we = true; else if (c[0] === 4) this.we = false;
    else if (this.we && c.length === 4 && [0x20, 0x52, 0xd8].includes(c[0])) { const z = { 0x20: 4096, 0x52: 32768, 0xd8: 65536 }[c[0]], s = a & ~(z - 1); f.fill(0xff, s, s + z); log.erase++; log.ops.push(['E', s, z]); this.we = false; }
    else if (this.we && c[0] === 2) { const p = a & ~255; for (let i = 4; i < c.length; i++) f[p + (a + i - 4 & 255)] &= c[i]; log.prog++; this.we = false; }
  }
}
// IO_QSPI: 値を覚えるだけ。STATUS は「CSは上がっている」を返す
class IOQ extends BasePeripheral { constructor(rp) { super(rp, 'IOQ'); this.r = new Uint32Array(1024); } readUint32(o) { return o < 0x40 && !(o & 4) ? 0x0a002200 : this.r[o >> 2]; } writeUint32(o, v) { this.r[o >> 2] = v; } }
export function make() {
  const rp = new RP2350({ coreArch: 'arm' }), q = new QMI(rp); rp.peripherals[0x400d0] = q; rp.qmi = q; rp.peripherals[0x40030] = new IOQ(rp);
  for (const k of ['warn', 'info', 'debug', 'error']) rp.logger[k] = () => {};
  const xip = a => { a >>>= 0; if (a >= 0x1c000000) { log.untrans++; return a & SIZE - 1; } const o = a & 0xffffff, t = q.r[(0x34 >> 2) + (o >>> 22)], base = (t & 0xfff) << 12, size = (t >>> 16 & 0x7ff) << 12, w = o & 0x3fffff; if (w >= size) { log.atransMiss++; return -1; } return base + w & SIZE - 1; };
  for (const [n, sh, arr] of [['readUint32', 2, 'flash32'], ['readUint16', 1, 'flash16'], ['readUint8', 0, 'flash']]) { const old = rp[n].bind(rp); rp[n] = a => { a >>>= 0; if (a >= 0x10000000 && a < 0x20000000 && !(a & (1 << sh) - 1) && !(a >= 0x18000000 && a < 0x1c000000)) { const p = xip(a); return p < 0 ? 0xffffffff : rp[arr][p >>> sh]; } return old(a); }; }
  const R = rp.reset.bind(rp); rp.resets = 0; rp.reset = (...a) => { rp.resets++; q.reset(); R(...a); };

  rp.watchdog.onWatchdogTrigger = () => { rp.fired = rp.watchdog.reason; rp.wasOn = rp.watchdog.enable; };
  return rp;
}

export function warm(old) { const rp = make(); rp.flash.set(old.flash); rp.sram.set(old.sram); rp.watchdog.scratchData.set(old.watchdog.scratchData); const b = old.peripherals[0x400e0], n = rp.peripherals[0x400e0]; if (b && b.bootram) n.bootram = b.bootram.slice(); rp.reset(); rp.watchdog.reason = old.fired; const w = rp.watchdog; let stale = old.watchdog.enable || old.wasOn; const W = w.writeUint32.bind(w), R = w.readUint32.bind(w); w.readUint32 = o => o === 0 && stale ? (R(0) | 1 << 30) >>> 0 : R(o); w.writeUint32 = (o, v) => { if (o === 0) stale = false; W(o, v); if (o === 4 && stale) { W(0, 1 << 30); log.stale = (log.stale || 0) + 1; } }; return rp; }
