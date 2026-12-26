# 本物の起動プログラムで土台を試す
RP2350のブートROMをそのまま動かす模型（npm の rp2350js 2.0.1）に、フラッシュの読み書き・番地の切り替え・リセットを足したもの。Wi-Fiの石は無いので、OSの画面までは進まない。
- `/tmp/emu` に置いて `npm i rp2350js@2.0.1` してから使う（スクリプトの中の場所は `/tmp/emu`）。
- rp2350js の直し2つ: `watchdog.js` の `TICK_FREQUENCY` を 1000000 に。`execute-thumb16.js` の ADD(上位レジスタ) で Rm が PC のとき `regs.pc + 2` を使う。
- `python3 scen.py` で場面を作り、`node s.mjs s_up.bin 110 after_up.bin` で動かす。up=更新して定着 / broken=起動しない土台 / nobuy=採用しない / sick=不調で自分から戻る / mig=前の並びからの引っ越し。
- ここで見つけた不具合: SDKの `rom_explicit_buy` は MicroPython では必ず -4 で断られる（だから modbasectl.c はROMを直接呼ぶ）。
