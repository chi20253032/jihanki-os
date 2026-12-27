# パソコン用のMicroPythonに、コントローラーの芯を入れる（テスト用。無線はにせもの）
SRC_USERMOD += $(USERMOD_DIR)/../../base/modjpad.c
CFLAGS_USERMOD += -DJPAD_HOST -I$(USERMOD_DIR)/../../base -include unistd.h -Wno-unused-value
