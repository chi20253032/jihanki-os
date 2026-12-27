# Bluetoothと、使わないセンサーの部品は入れない
freeze("$(PORT_DIR)/modules")
include("$(MPY_DIR)/extmod/asyncio")
freeze("$(PORT_DIR)/../../../jh_frozen")
