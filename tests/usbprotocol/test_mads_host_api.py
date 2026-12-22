#!/usr/bin/env python3
# TuxPilot MADS v1: the host side of the MADS firmware hunks, without hardware
import os
import subprocess
import tempfile
import unittest

from panda import Panda

BOARD_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../board")


class FakeHandle:
  def __init__(self, read_data=b""):
    self.read_data = read_data
    self.writes = []
    self.reads = []

  def controlWrite(self, request_type, request, value, index, data, timeout=0, expect_disconnect=False):
    self.writes.append((request_type, request, value, index, data))

  def controlRead(self, request_type, request, value, index, length, timeout=0):
    self.reads.append((request_type, request, value, index, length))
    return self.read_data


def fake_panda(handle: FakeHandle) -> Panda:
  p = Panda.__new__(Panda)
  p._handle = handle
  p.health_version = Panda.HEALTH_PACKET_VERSION
  return p


class TestMadsHostApi(unittest.TestCase):
  def test_health_struct_matches_firmware(self):
    # the host struct is parsed from health.h; check it against the compiler's layout of health_t
    src = '#include <stdint.h>\n#include "health.h"\nint main(void) { return (int)sizeof(struct health_t); }\n'
    with tempfile.TemporaryDirectory() as tmp:
      c, exe = os.path.join(tmp, "t.c"), os.path.join(tmp, "t")
      with open(c, "w") as f:
        f.write(src)
      subprocess.check_call(["cc", "-I", BOARD_DIR, c, "-o", exe])
      size = subprocess.run([exe], check=False).returncode
    self.assertEqual(Panda.HEALTH_STRUCT.size, size)
    self.assertEqual(Panda.HEALTH_STRUCT.format[-1], "B")  # controls_allowed_sp_pkt, the last field

  def test_health_controls_allowed_sp(self):
    n = len(Panda.HEALTH_STRUCT.unpack(bytes(Panda.HEALTH_STRUCT.size)))
    for byte, lateral, longitudinal in ((0, 0, 0), (1, 1, 0), (3, 1, 1), (2, 0, 1)):
      with self.subTest(byte=byte):
        values = [0] * (n - 1) + [byte]
        health = fake_panda(FakeHandle(Panda.HEALTH_STRUCT.pack(*values))).health()
        self.assertEqual(lateral, health["controls_allowed_lateral"])
        self.assertEqual(longitudinal, health["controls_allowed_longitudinal"])

  def test_send_heartbeat(self):
    handle = FakeHandle()
    p = fake_panda(handle)
    p.send_heartbeat()
    p.send_heartbeat(engaged=False)
    p.send_heartbeat(engaged=True, engaged_mads=True)
    p.send_heartbeat(engaged=False, engaged_mads=True)
    # 0xf3: param1 = engaged, param2 = engaged_mads (the firmware ignored param2 before MADS)
    self.assertEqual([(w[1], w[2], w[3]) for w in handle.writes], [(0xf3, True, False), (0xf3, False, False), (0xf3, True, True), (0xf3, False, True)])

  def test_inject_mpu_fault(self):
    handle = FakeHandle()
    p = fake_panda(handle)
    p.inject_mpu_fault()
    p.inject_mpu_fault(lateral=True)
    self.assertEqual([(w[1], w[2]) for w in handle.writes], [(0xee, 0), (0xee, 1)])


if __name__ == "__main__":
  unittest.main()
