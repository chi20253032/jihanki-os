#!/bin/sh
# 中継つきの本体を作る: sh firmware/build.sh  （arm-none-eabi-gcc と cmake が必要）
set -e
here=$(cd "$(dirname "$0")" && pwd)
git clone -q --depth 1 -b v1.26.1 https://github.com/micropython/micropython.git /tmp/jihanki-mp
cd /tmp/jihanki-mp && make -C ports/rp2 BOARD=RPI_PICO2_W submodules && git apply "$here/micropython.patch"
(cd lib/cyw43-driver && git apply "$here/cyw43.patch")
make -C mpy-cross -j2 && cd ports/rp2
make BOARD=RPI_PICO2_W USER_C_MODULES="$here/relay/micropython.cmake" -j2
