"""Identify the source of an accepted hotspot socket using the Windows IP Helper tables."""
import ctypes
from ctypes import wintypes
import ipaddress
import re
import sys


class Neighbor(ctypes.Structure):
    _fields_ = [("index", wintypes.DWORD), ("length", wintypes.DWORD),
                ("physical", ctypes.c_ubyte * 8), ("ipv4", wintypes.DWORD),
                ("kind", wintypes.DWORD)]


def station_checker(cfg):
    index = cfg["interface_index"]
    lan = ipaddress.IPv4Network(cfg["approved_lan"])
    host = ipaddress.IPv4Address(cfg["host"])
    mac = cfg["station_mac"]
    if not isinstance(mac, str) or not re.fullmatch(r"(?:[a-f0-9]{2}:){5}[a-f0-9]{2}", mac):
        raise ValueError("invalid hotspot station mapping")
    expected = bytes.fromhex(mac.replace(":", ""))
    api = ctypes.WinDLL("iphlpapi")
    def check(addr):
        if addr not in lan or addr in {host, lan.network_address, lan.broadcast_address}:
            raise ValueError("unexpected hotspot source")
        ip = int.from_bytes(addr.packed, sys.byteorder)
        best = wintypes.DWORD()
        if api.GetBestInterface(wintypes.DWORD(ip), ctypes.byref(best)) or best.value != index:
            raise ValueError("hotspot station route changed")
        size = wintypes.ULONG()
        if api.GetIpNetTable(None, ctypes.byref(size), False) != 122 or not 4 <= size.value <= 16*1024*1024:
            raise ValueError("neighbor table unavailable")
        table = ctypes.create_string_buffer(size.value)
        if api.GetIpNetTable(table, ctypes.byref(size), False):
            raise ValueError("neighbor table changed during lookup")
        count = wintypes.DWORD.from_buffer(table).value
        width = ctypes.sizeof(Neighbor)
        if 4 + count*width > size.value:
            raise ValueError("incomplete neighbor table")
        for i in range(count):
            row = Neighbor.from_buffer(table, 4+i*width)
            if (row.ipv4 == ip and row.index == index and row.kind in (3,4)
                    and row.length == len(expected) and bytes(row.physical[:row.length]) == expected):
                return
        raise ValueError("source is not the observed hotspot station")
    return check
