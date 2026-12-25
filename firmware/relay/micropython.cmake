add_library(usermod_netrelay INTERFACE)
target_sources(usermod_netrelay INTERFACE ${CMAKE_CURRENT_LIST_DIR}/modnetrelay.c)
target_include_directories(usermod_netrelay INTERFACE ${CMAKE_CURRENT_LIST_DIR})
target_link_libraries(usermod INTERFACE usermod_netrelay)
