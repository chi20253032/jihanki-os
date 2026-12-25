add_library(usermod_napt INTERFACE)
target_sources(usermod_napt INTERFACE ${CMAKE_CURRENT_LIST_DIR}/modnapt.c)
target_include_directories(usermod_napt INTERFACE ${CMAKE_CURRENT_LIST_DIR})
target_link_libraries(usermod INTERFACE usermod_napt)
