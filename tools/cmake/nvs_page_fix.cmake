# Taken from IT-and-MORE-Systems/simplego-phone, tools/cmake/nvs_page_fix.cmake, main f2495d9c ("Phone 38"); only the pointers to the
# host test are this repository's. #179.
#
# ESP-IDF 6.1.1's NVS (and 5.5.6's) loses a record when the power goes while it is replaced. A blob is its data, then its index. If only
# the new data is there, the next start takes the data of the OLD version for a duplicate of it (the look at the last item of a page leaves
# out the chunk's number, which holds the version), erases it, and then drops the new data, which has no index. Both are gone.
# components/simplego_tor/test/host_nvs/run.sh shows it for a blob of the size of Tor's Guard state.
#
# The build compiles a copy of that one file with the number in the look. The ESP-IDF itself is not touched. An ESP-IDF whose file differs
# stops here: see whether it still needs this. Espressif has changed the place in the development branch (e4cd1639, 2026-12-22, as the
# Phone's file records); the first ESP-IDF with that change needs none of this file.
#
# Use: include() it in the project's CMakeLists.txt and call sg_nvs_page_fix() after project().
function(sg_nvs_page_fix)
    idf_build_get_property(idf_path IDF_PATH)
    set(src "${idf_path}/components/nvs_flash/src/nvs_page.cpp")
    set(old "findItem(item.nsIndex, item.datatype, item.key, findItemIndex, dupItem)")
    set(new "findItem(item.nsIndex, item.datatype, item.key, findItemIndex, dupItem, item.chunkIndex)")
    file(READ "${src}" text)
    string(FIND "${text}" "${old}" at)
    if(at EQUAL -1)
        message(FATAL_ERROR "nvs_page.cpp of this ESP-IDF is another one: does components/simplego_tor/test/host_nvs/run.sh show no lost state without tools/cmake/nvs_page_fix.cmake? Then remove it.")
    endif()
    string(REPLACE "${old}" "${new}" text "${text}")
    set(out "${CMAKE_BINARY_DIR}/nvs_page_fix/nvs_page.cpp")
    file(CONFIGURE OUTPUT "${out}" CONTENT "${text}" @ONLY)
    idf_component_get_property(lib nvs_flash COMPONENT_LIB)
    get_target_property(list ${lib} SOURCES)
    set(kept "")
    set(found FALSE)
    foreach(s IN LISTS list)
        if(s MATCHES "nvs_page\\.cpp$")
            set(found TRUE)
        else()
            list(APPEND kept "${s}")
        endif()
    endforeach()
    if(NOT found)
        message(FATAL_ERROR "nvs_page.cpp is not among the sources of nvs_flash")
    endif()
    set_target_properties(${lib} PROPERTIES SOURCES "${kept}")
    target_sources(${lib} PRIVATE "${out}")
    target_include_directories(${lib} PRIVATE "${idf_path}/components/nvs_flash/src")
endfunction()
