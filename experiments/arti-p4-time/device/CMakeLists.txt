# #090 Tor over Ethernet on the Waveshare ESP32-P4 (COM8, LAB ONLY): the #088
# image with a clock established over Tor instead of the PC's UTC.
cmake_minimum_required(VERSION 3.22)
include($ENV{IDF_PATH}/tools/cmake/project.cmake)
project(tor_time_device)
