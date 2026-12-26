import fs from 'fs'; import { M, log } from './run.mjs';
const [, , img, sec = '80', out] = process.argv; const m = new M(fs.readFileSync(img), ['b1.elf', 'b2.elf', 'b900.elf', 'b3.elf', 'b1o.elf']);
let ok = m.run(+sec, (process.env.UNTIL ? new RegExp(process.env.UNTIL) : /\[END\]/)); console.log('ignored', log.ignored, '\n--', ok ? 'END' : 'timeout', 'sim', (m.sim / 1e9).toFixed(1), 'boots', m.boots, 'ops', JSON.stringify(log.ops.filter(x => x[1] < 0x200000)));
if (ok) { m.power(); ok = m.run(60, (process.env.UNTIL ? new RegExp(process.env.UNTIL) : /\[END\]/)); console.log('\n-- 2nd', ok); }
if (out) fs.writeFileSync(out, m.rp.flash.slice(0, 4 << 20));
