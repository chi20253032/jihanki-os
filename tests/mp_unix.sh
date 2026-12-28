#!/bin/sh
# 送信とコントローラーの芯を入れた、パソコン用のMicroPythonを作る: sh tests/mp_unix.sh 出力先
# 版は firmware/build.sh と同じにする
set -e
out=$1; here=$(cd "$(dirname "$0")/.." && pwd)
tag=$(sed -n 's/.*git clone .* -b \(v[0-9.]*\) .*/\1/p' "$here/firmware/build.sh"); [ -n "$tag" ]
w=$(mktemp -d)/mp
git clone -q --depth 1 -b "$tag" https://github.com/micropython/micropython.git "$w"
o="USER_C_MODULES=$here/firmware/unix MICROPY_PY_FFI=0 MICROPY_PY_BTREE=0"
{ make -C "$w/mpy-cross" -j"$(nproc)" && make -C "$w/ports/unix" $o submodules && make -C "$w/ports/unix" -j"$(nproc)" $o; } > "$w.log" 2>&1 || { tail -30 "$w.log"; exit 1; }
mkdir -p "$(dirname "$out")"; cp "$w/ports/unix/build-standard/micropython" "$out"
"$out" -c 'import sys, jsend, jpad; print("できました:", sys.version)'
