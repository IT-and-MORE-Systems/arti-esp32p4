# #088 Tor over Ethernet on the Waveshare ESP32-P4 (COM8, LAB ONLY): the #084
# Tor client (Rust archive) with the RMII Ethernet as the only uplink.
cmake_minimum_required(VERSION 3.22)
include($ENV{IDF_PATH}/tools/cmake/project.cmake)
project(tor_eth_device)
