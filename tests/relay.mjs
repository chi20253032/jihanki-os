// 中継所（relay/）を手元で動かす: node tests/relay.mjs ポート   （要 miniflare@4）
import { Miniflare } from 'miniflare';
import { readFileSync } from 'node:fs';
const SRC = process.env.RELAY_SRC || new URL('../relay/src/index.js', import.meta.url).pathname;
const mf = new Miniflare({ port: +process.argv[2], host: '127.0.0.1', modules: [{ type: 'ESModule', path: 'index.js', contents: readFileSync(SRC, 'utf8') }, ...['vision.js', 'blind.js', 'work.js'].map(f => ({ type: 'ESModule', path: f, contents: readFileSync(SRC.replace('index.js', f), 'utf8') })), ...['screen.html', 'vision.txt', 'rules.txt'].map(f => ({ type: 'Text', path: f, contents: readFileSync(SRC.replace('index.js', f), 'utf8') }))], compatibilityDate: '2025-06-01', durableObjects: { ROOM: { className: 'Room', useSQLite: true } } });
await mf.ready; console.log('READY');
process.on('SIGTERM', async () => { await mf.dispose(); process.exit(0); });
