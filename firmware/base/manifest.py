# Bluetoothと、使わないセンサーの部品は入れない
freeze("$(PORT_DIR)/modules")
include("$(MPY_DIR)/extmod/asyncio")
require("ssl")       # GitHubとの暗号通信。外すと、更新を受け取れなくなる
freeze("$(PORT_DIR)/../../../jh_frozen")
