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
target_sources(usermod_basectl INTERFACE ${CMAKE_CURRENT_LIST_DIR}/modbasectl.c ${CMAKE_CURRENT_LIST_DIR}/modjcore.c ${CMAKE_CURRENT_LIST_DIR}/modjsend.c)
target_include_directories(usermod_basectl INTERFACE ${CMAKE_CURRENT_LIST_DIR} ${PICO_SDK_PATH}/src/common/boot_picoboot_headers/include)
# Bluetoothを外すと足りなくなる場所。MicroPython側の設定を先に使うよう、SYSTEMにする
target_include_directories(usermod_basectl SYSTEM INTERFACE ${PICO_SDK_PATH}/src/rp2_common/pico_cyw43_driver/include)
target_compile_definitions(usermod_basectl INTERFACE
    JIHANKI_BASE=${JIHANKI_BASE} JIHANKI_BROKEN=${JIHANKI_BROKEN}
    PICO_CRT0_VERSION_MAJOR=1 PICO_CRT0_VERSION_MINOR=${JIHANKI_BASE}
    PICO_CRT0_IMAGE_TYPE_TBYB=${JIHANKI_TBYB})
target_link_libraries(usermod INTERFACE usermod_basectl)
