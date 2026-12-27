include(${CMAKE_CURRENT_LIST_DIR}/../relay/micropython.cmake)
if(NOT DEFINED JIHANKI_BASE)
    set(JIHANKI_BASE 1)
endif()
if(NOT DEFINED JIHANKI_BROKEN)
    set(JIHANKI_BROKEN 0)
endif()
if(NOT DEFINED JIHANKI_TBYB)
    set(JIHANKI_TBYB 0)
endif()
add_library(usermod_basectl INTERFACE)
target_sources(usermod_basectl INTERFACE ${CMAKE_CURRENT_LIST_DIR}/modbasectl.c ${CMAKE_CURRENT_LIST_DIR}/modjcore.c ${CMAKE_CURRENT_LIST_DIR}/modjsend.c ${CMAKE_CURRENT_LIST_DIR}/modjpad.c)
target_include_directories(usermod_basectl INTERFACE ${CMAKE_CURRENT_LIST_DIR} ${PICO_SDK_PATH}/src/common/boot_picoboot_headers/include)
# Bluetoothを外すと足りなくなる場所。MicroPython側の設定を先に使うよう、SYSTEMにする
target_include_directories(usermod_basectl SYSTEM INTERFACE ${PICO_SDK_PATH}/src/rp2_common/pico_cyw43_driver/include)
target_compile_definitions(usermod_basectl INTERFACE
    JIHANKI_BASE=${JIHANKI_BASE} JIHANKI_BROKEN=${JIHANKI_BROKEN}
    PICO_CRT0_VERSION_MAJOR=1 PICO_CRT0_VERSION_MINOR=${JIHANKI_BASE}
    PICO_CRT0_IMAGE_TYPE_TBYB=${JIHANKI_TBYB})
# Switchとつなぐ無線。BTstackから、Bluetooth Classicのコントローラーに要る所だけを入れる
set(JB ${MICROPY_DIR}/lib/btstack/src)
set(JC ${PICO_SDK_PATH}/src/rp2_common/pico_cyw43_driver)
target_sources(usermod_basectl INTERFACE ${JB}/hci.c ${JB}/hci_cmd.c ${JB}/hci_dump.c ${JB}/l2cap.c ${JB}/l2cap_signaling.c ${JB}/ad_parser.c
    ${JB}/btstack_linked_list.c ${JB}/btstack_memory.c ${JB}/btstack_memory_pool.c ${JB}/btstack_run_loop.c ${JB}/btstack_run_loop_base.c ${JB}/btstack_util.c ${JB}/btstack_hid_parser.c ${JB}/btstack_hid.c ${JB}/btstack_tlv.c
    ${CMAKE_CURRENT_LIST_DIR}/pad_hid.c ${JB}/classic/sdp_server.c ${JB}/classic/sdp_util.c ${JB}/classic/device_id_server.c
    ${JC}/btstack_hci_transport_cyw43.c ${JC}/btstack_chipset_cyw43.c)
target_include_directories(usermod_basectl SYSTEM INTERFACE ${CMAKE_CURRENT_LIST_DIR}/bt ${JB} ${JC}/cybt_shared_bus ${MICROPY_DIR}/lib/cyw43-driver/src ${MICROPY_DIR}/lib/cyw43-driver/firmware)
target_compile_definitions(usermod_basectl INTERFACE CYW43_ENABLE_BLUETOOTH=1)
target_link_libraries(usermod INTERFACE usermod_basectl)
