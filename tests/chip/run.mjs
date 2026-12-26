import { make, warm, log } from './chip.mjs';
import { execSync } from 'child_process';
export { log };
const nm = e => Object.fromEntries(execSync(`arm-none-eabi-nm ${e}`, { maxBuffer: 1 << 26 }).toString().split('\n').map(l => l.split(' ')).filter(x => x.length === 3).map(([a, , n]) => [n, parseInt(a, 16)]));
// rp を sec 秒（実時間）か、until に合う出力が出るまで動かす

export class M {
  constructor(flash, elfs) { this.rp = make(); this.rp.flash.set(flash); this.rp.reset(); this.out = ''; this.sim = 0; this.boots = 1; this.tx = new Set(); this.pan = new Map(); for (const e of elfs) { const s = nm(e); this.tx.add(s.mp_hal_stdout_tx_strn & ~1); this.pan.set(s.HardFault_Handler & ~1, 'HardFault'); this.pan.set(s.panic & ~1, 'panic'); } }
  power() { const f = this.rp.flash.slice(0, 4 << 20); this.rp = make(); this.rp.flash.set(f); this.rp.reset(); this.say('   <<電源を入れ直し>>\n'); }
  say(s) { this.out += s; process.stdout.write(Buffer.from(s, 'latin1').length === s.length && !/[^\x00-\xff]/.test(s) ? Buffer.from(s, 'latin1') : s); }
  run(sec, until) {
    const t = Date.now(), from = this.out.length;
    while (Date.now() - t < sec * 1000) {
      let rp = this.rp, c = rp.core[0], r = c.regs.r;
      for (let i = 0; i < 20000; i++) {
        const pc = c.regs.pc >>> 0;
        if (this.tx.has(pc)) { const a = r[0] >>> 0, n = r[1] >>> 0; let s = ''; for (let k = 0; k < Math.min(n, 4000); k++) s += String.fromCharCode(rp.readUint8(a + k)); this.say(s); }
        if (this.pan.has(pc) && !rp.panic) { rp.panic = this.pan.get(pc); this.say('!! ' + rp.panic + '\n'); }
        const e = rp.stepCores(); let ns = e * 1e9 / 150e6; if (c.waiting) ns = Math.max(ns, 20000); rp.clock.tick(ns); this.sim += ns;
        if (rp.fired) { this.boots++; this.say(`   <<reset ${(this.sim / 1e9).toFixed(1)}s>>\n`); this.rp = warm(rp); break; }
      }
      if (until && until.test(this.out.slice(from))) return true;
    }
    return false;
  }
}
