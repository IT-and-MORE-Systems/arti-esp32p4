# #078 C6 updater. A separate P4 application with the C6 co-processor image
# embedded. The project keeps the name arti_runtime_probe because the COM8
# board procedure installs exactly that factory application file.
cmake_minimum_required(VERSION 3.22)
include($ENV{IDF_PATH}/tools/cmake/project.cmake)
project(arti_runtime_probe)
include("${CMAKE_CURRENT_SOURCE_DIR}/main/h78/overlay.cmake")
