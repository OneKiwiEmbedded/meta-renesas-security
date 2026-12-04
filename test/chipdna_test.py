#!/usr/bin/env python3
"""
ChipDNA test for OneKiwi SOM RZ/V2L: DS2477 (I2C) + DS28E50 (1-Wire).

READ-ONLY on chip memory. The only writes are the DS2477 1-Wire master
port configuration (speed, timings, pull-up) which is volatile (lost at
power-off). No Write Memory, Set Page Protection, Compute and Lock Secret
or Device Disable command is ever sent.

Packet formats follow the MAXREFDES9008 library (DS2477.c / DS28E50.c).

Usage:
    python3 chipdna_test.py          # i2c-3 (U19 on SOM)
    python3 chipdna_test.py 1        # other bus
"""
import fcntl
import os
import sys
import time

I2C_SLAVE = 0x0706
ADDR = 0x23

RESULT = {0xAA: "OK", 0x55: "already protected", 0x77: "invalid parameter",
          0x88: "device disabled", 0x22: "1-Wire comms fail",
          0x33: "no 1-Wire presence", 0x00: "not detected", 0xDD: "entropy fail"}


def crc8(data):
    crc = 0
    for b in data:
        crc ^= b
        for _ in range(8):
            crc = (crc >> 1) ^ 0x8C if crc & 1 else crc >> 1
    return crc


class DS2477:
    def __init__(self, bus):
        self.fd = os.open("/dev/i2c-%d" % bus, os.O_RDWR)

    def _addr(self, a):
        fcntl.ioctl(self.fd, I2C_SLAVE, a)

    def general_call(self):
        """Power-up: chip answers 0x00 only until it receives a first command."""
        self._addr(0x00)
        try:
            os.write(self.fd, bytes([0xAA]))
            gc = True
        except OSError:
            gc = False          # already at 0x23
        time.sleep(0.05)
        self._addr(ADDR)
        try:
            os.read(self.fd, 11)
        except OSError:
            pass
        return gc

    def cmd(self, packet, rxlen, delay=0.05):
        self._addr(ADDR)
        os.write(self.fd, bytes(packet))
        time.sleep(delay)
        return os.read(self.fd, rxlen)

    # ---- DS2477 commands (read-only) ----
    def read_status(self):
        return self.cmd([0xAA], 11)

    def read_memory(self, page):
        return self.cmd([0x44, 1, page], 34)

    def read_rng(self, n):
        return self.cmd([0xD2, 1, n & 0x7F], 2 + n)

    def read_port_cfg(self, reg):
        return self.cmd([0x52, 1, reg], 4, 0.01)

    # ---- volatile 1-Wire master configuration ----
    def write_port_cfg(self, reg, lo, hi):
        return self.cmd([0x99, 3, reg, lo, hi], 2, 0.02)

    # ---- 1-Wire ----
    def ow_reset(self):
        # 1-Wire Script (0x88), primitive 0 = reset, param 0x80 = standard speed
        return self.cmd([0x88, 2, 0x00, 0x80], 3, 0.02)

    def ow_write_block(self, data, reset=False, spu=False):
        return self.cmd([0x68, len(data) + 1, (spu << 2) | reset] + list(data), 2, 0.05)

    def ow_read_block(self, n):
        return self.cmd([0x50, 1, n], n + 2, 0.05)

    def ow_search(self, first=True, code=0xF0):
        # param: search_rst<<2 | ignore<<1 | ow_reset
        return self.cmd([0x11, 2, (first << 2) | 1, code], 11, 0.1)


def res(r):
    return "0x%02x (%s)" % (r[1], RESULT.get(r[1], "?"))


def step(title):
    print("\n[%s]" % title)


def main():
    bus = int(sys.argv[1]) if len(sys.argv) > 1 else 3
    d = DS2477(bus)
    ok = True

    step("1. Khoi tao DS2477 (General Call 0x00 -> 0x23) tren i2c-%d" % bus)
    gc = d.general_call()
    print("  General call 0x00: %s" % ("ACK (chip vua power-up -> da chuyen sang 0x23)" if gc
                                         else "khong ACK (chip da o 0x23 tu truoc, hoac khong co chip)"))

    step("2. DS2477 Read Status (0xAA)")
    try:
        r = d.read_status()
    except OSError as e:
        print("  LOI: %s -> khong co DS2477 tren i2c-%d" % (e.strerror, bus))
        return 1
    print("  Result: %s" % res(r))
    print("  Page protection (page 0..8): %s" % r[2:11].hex(" "))

    step("3. DS2477 ROM ID / MAN ID (Read Memory page 7)")
    r = d.read_memory(7)
    print("  Result: %s" % res(r))
    page = r[2:34]
    man = page[22:24]
    rom = page[24:32]
    c = crc8(rom)
    print("  MAN ID : %s" % man.hex(" "))
    print("  ROM ID : %s   CRC8 %s" % (rom.hex(" "), "OK" if c == 0 else "SAI (0x%02x)" % c))
    ok &= (r[1] == 0xAA and c == 0)

    step("4. DS2477 Read RNG (16 byte)")
    r = d.read_rng(16)
    print("  Result: %s" % res(r))
    print("  RNG    : %s" % r[2:].hex(" "))
    r2 = d.read_rng(16)
    print("  RNG #2 : %s   (%s)" % (r2[2:].hex(" "), "khac lan 1 -> OK" if r2[2:] != r[2:] else "TRUNG!"))

    step("5. Cau hinh 1-Wire master (volatile): standard speed, timing preset 6, RPUP")
    cfg = d.read_port_cfg(0)
    d.write_port_cfg(0, 0x00, cfg[3] & 0x7F)          # master config: 1WS=0 (standard)
    for reg in range(1, 9):                           # standard tRSTL..tREC = preset 6
        d.write_port_cfg(reg, 0x06, 0x00)
    w = d.write_port_cfg(0x11, 0x12, 0x80)            # RPUP_BUF: VTH medium, VIAPO low, RWPU 1000
    print("  Write RPUP_BUF: %s" % res(w))

    step("6. 1-Wire Reset (tim thiet bi tren DS_1W)")
    r = d.ow_reset()
    st = r[2]
    print("  Result: %s   status=0x%02x  presence(PPD)=%d  short(SD)=%d  level(LL)=%d"
          % (res(r), st, (st >> 1) & 1, (st >> 2) & 1, (st >> 3) & 1))
    if not (st >> 1) & 1:
        print("  -> KHONG co thiet bi 1-Wire tren DS_1W (chua gan DS28E50?)")
        print("\nKET QUA: DS2477 %s, DS28E50 khong thay" % ("OK" if ok else "LOI"))
        return 0 if ok else 1

    step("7. Kich hoat ROM ID DS28E50 (Skip ROM + Read Status gia)")
    d.ow_write_block([0xCC, 0x66, 1, 0xAA], reset=True)
    d.ow_read_block(2)
    d.ow_write_block([0xAA], spu=True)
    time.sleep(0.05)
    d.ow_read_block(14)

    step("8. 1-Wire Search (0xF0) -> ROM ID DS28E50")
    first = True
    found = 0
    for _ in range(4):
        r = d.ow_search(first)
        first = False
        if r[1] != 0xAA:
            print("  Result: %s" % res(r))
            break
        rom = r[2:10]
        c = crc8(rom)
        print("  ROM ID : %s   family=0x%02x  CRC8 %s"
              % (rom.hex(" "), rom[0], "OK" if c == 0 else "SAI (0x%02x)" % c))
        if c == 0:
            found += 1
        if r[10]:
            break

    print("\nKET QUA: DS2477 %s, DS28E50 %s"
          % ("OK" if ok else "LOI", "OK (%d chip)" % found if found else "khong doc duoc ROM ID"))
    ok &= found > 0
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
