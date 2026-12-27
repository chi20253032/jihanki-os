// 中継所（relay/）を手元で動かす: node tests/relay.mjs ポート   （要 miniflare@4）
import { Miniflare } from 'miniflare';
import { readFileSync } from 'node:fs';
const mf = new Miniflare({ port: +process.argv[2], host: '127.0.0.1', modules: [{ type: 'ESModule', path: 'index.js', contents: readFileSync(new URL('../relay/src/index.js', import.meta.url), 'utf8') }], compatibilityDate: '2025-06-01', durableObjects: { ROOM: { className: 'Room', useSQLite: true } } });
await mf.ready; console.log('READY');
process.on('SIGTERM', async () => { await mf.dispose(); process.exit(0); });
