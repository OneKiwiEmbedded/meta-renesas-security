#!/usr/bin/env python3
"""
I2C scanner for OneKiwi SOM RZ/V2L (replacement for i2cdetect).

Only sends the address byte (zero-length write) -> nothing is written
to any chip, safe to run any number of times.

DS2477 note: after power-up the DS2477 answers ONLY the general call
address 0x00. It moves to its real address 0x23 after it receives a
first command there (DS2477 Security UG, "Power-Up I2C General Call").
So before scanning, this script sends a general call with Read Status
(0xAA, read-only) and reads the result back from 0x23.

Usage:
    python3 i2c_scan.py            # scan all /dev/i2c-* buses
    python3 i2c_scan.py 3          # scan only i2c-3
    python3 i2c_scan.py --no-init  # skip the DS2477 general call
"""
import ctypes
import fcntl
import glob
import os
import sys
import time

I2C_SLAVE = 0x0706
I2C_RDWR = 0x0707
DS2477_ADDR = 0x23

KNOWN = {
    (3, 0x0A): "SGTL5000 audio codec",
    (3, 0x12): "PMIC RAA215300",
    (3, 0x6F): "RTC (in PMIC)",
    (3, 0x23): "DS2477 ChipDNA (I2C -> 1-Wire)",
    (1, 0x23): "DS2477 ChipDNA (I2C -> 1-Wire)",
    (1, 0x76): "BME280/BMP280 sensor",
    (0, 0x3D): "ADV7535 HDMI bridge",
    (2, 0x3C): "OV5645 camera",
}


def ds2477_init(bus):
    """General call 0x00 <- Read Status (0xAA), then read 11 bytes from 0x23.
    Returns the response bytes, or None if nothing answered."""
    try:
        fd = os.open("/dev/i2c-%d" % bus, os.O_RDWR)
    except OSError:
        return None
    try:
        # 1st try: general call (chip just powered up, still at 0x00)
        fcntl.ioctl(fd, I2C_SLAVE, 0x00)
        try:
            os.write(fd, bytes([0xAA]))
        except OSError:
            # no answer on 0x00 -> chip (if any) is already at 0x23
            fcntl.ioctl(fd, I2C_SLAVE, DS2477_ADDR)
            try:
                os.write(fd, bytes([0xAA]))
            except OSError:
                return None
        time.sleep(0.05)
        fcntl.ioctl(fd, I2C_SLAVE, DS2477_ADDR)
        try:
            return os.read(fd, 11)
        except OSError:
            return None
    finally:
        os.close(fd)


class I2cMsg(ctypes.Structure):
    _fields_ = [("addr", ctypes.c_uint16), ("flags", ctypes.c_uint16),
                ("len", ctypes.c_uint16), ("buf", ctypes.c_void_p)]


class I2cRdwrData(ctypes.Structure):
    _fields_ = [("msgs", ctypes.POINTER(I2cMsg)), ("nmsgs", ctypes.c_uint32)]


def probe(fd, addr):
    msg = (I2cMsg * 1)(I2cMsg(addr, 0, 0, None))
    try:
        fcntl.ioctl(fd, I2C_RDWR, I2cRdwrData(msg, 1))
        return True
    except OSError:
        return False


def scan(bus):
    path = "/dev/i2c-%d" % bus
    try:
        fd = os.open(path, os.O_RDWR)
    except OSError as e:
        print("%s: cannot open (%s)" % (path, e.strerror))
        return []
    found = [a for a in range(0x08, 0x78) if probe(fd, a)]
    os.close(fd)

    print("\n=== %s ===" % path)
    print("     " + " ".join("%2x" % c for c in range(16)))
    for row in range(0, 0x80, 0x10):
        cells = []
        for col in range(16):
            a = row + col
            if a < 0x08 or a > 0x77:
                cells.append("  ")
            elif a in found:
                cells.append("%02x" % a)
            else:
                cells.append("--")
        print("%02x:  %s" % (row, " ".join(cells)))

    if found:
        for a in found:
            print("  0x%02x  %s" % (a, KNOWN.get((bus, a), "unknown")))
    else:
        print("  (no device)")
    return found


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    do_init = "--no-init" not in sys.argv
    if args:
        buses = [int(args[0])]
    else:
        buses = sorted(int(p.split("-")[-1]) for p in glob.glob("/dev/i2c-*"))

    status = {}
    if do_init:
        for b in buses:
            status[b] = ds2477_init(b)

    results = {b: scan(b) for b in buses}

    print()
    for b in buses:
        if DS2477_ADDR in results[b]:
            r = status.get(b)
            extra = ""
            if r:
                extra = "  Read Status: %s (%s)" % (
                    r.hex(" "), "OK" if r[1] == 0xAA else "result 0x%02x" % r[1])
            print("DS2477 (0x23 on i2c-%d): FOUND%s" % (b, extra))
    if 3 in results and DS2477_ADDR not in results[3]:
        print("DS2477 (0x23 on i2c-3): NOT FOUND")


if __name__ == "__main__":
    main()
