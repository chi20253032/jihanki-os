# make -C firmware/relay/engine MPY_DIR=/path/to/micropython  → relay_engine.mpy
MOD = relay_engine
SRC = engine.c
ARCH ?= armv7m
LINK_RUNTIME = 1
include $(MPY_DIR)/py/dynruntime.mk
