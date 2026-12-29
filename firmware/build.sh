#!/bin/sh
# 土台（MicroPython本体）を作る: sh firmware/build.sh 番号   （arm-none-eabi-gcc と cmake が必要）
# 番号1はUSB用。2から先はWi-Fiで配る用（お試し起動つき）。900は「戻る機能」の試験用
# 番号の代わりに src とすると、MicroPythonのソースの用意だけをする
set -e
n=${1:?番号を付けてください}
here=$(cd "$(dirname "$0")" && pwd)
w=/tmp/jihanki-mp
if [ ! -d $w ]; then
  git clone -q --depth 1 -b v1.26.1 https://github.com/micropython/micropython.git $w
  cd $w && make -C ports/rp2 BOARD=RPI_PICO2_W submodules && git submodule update -q --init lib/btstack && git apply "$here/micropython.patch"
  (cd lib/cyw43-driver && git apply "$here/cyw43.patch")
  make -C mpy-cross -j2
fi
[ "$n" = src ] && exit 0
python3 "$here/../tools/make_factory.py" $w/../jh_frozen
tbyb=1; broken=0; [ "$n" = 1 ] && tbyb=0; [ "$n" = 900 ] && broken=1
cd $w/ports/rp2 && rm -rf build-base       # 前の番号が残らないように、毎回最初から作る
o="BOARD=RPI_PICO2_W BUILD=build-base USER_C_MODULES=$here/base/micropython.cmake FROZEN_MANIFEST=$here/base/manifest.py"
CMAKE_ARGS="-DJIHANKI_BASE=$n -DJIHANKI_TBYB=$tbyb -DJIHANKI_BROKEN=$broken" make $o -j2
mkdir -p "$here/dist"
[ "$n" = 1 ] || cp build-base/firmware.bin "$here/dist/$([ "$n" = 900 ] && echo broken || echo base)-$n.bin"
echo "できました: $w/ports/rp2/build-base/firmware.bin"
