"""A fake 8K dongle with an ATK F1 Ultimate behind it, built from a real EEPROM dump."""
from atk import protocol as p

# EEPROM 0x00-0x4F read from a real ATK F1 Ultimate (CID 2, MID 42).
DUMP = bytes.fromhex(
    "01540451025300550055"  # 0x00 rate 1000 Hz, 4 stages, active stage index 2
    "084d272700074f4f00b7"  # 0x0a lift-off, stage 1 = 400, stage 2 = 800
    "6363008f9f9f00173f3f"  # 0x14 stage 3 = 1000, stage 4 = 1600, stages 5-8 = 3200
    "44933f3f44933f3f4493"
    "3f3f4493ff00005600ff"  # 0x2c colors
    "00560000ff56ff00ff57"
    "ff00ff57ff00ff57ff00"
    "ff57ff00ff57025380d5")

# EEPROM 0xA0-0xC0 from the same mouse: debounce 4 ms, motion sync on, angle snapping on...
DUMP_A0 = bytes.fromhex(
    "01ff00ff0709460055045101540" "64f01540154005500550" "64f00550a4b0055015400"
    .replace(" ", ""))


class FakeDongle:
    def __init__(self, cid=2, mid=42, awake=True):
        self.eeprom = bytearray(0x200)
        self.eeprom[:len(DUMP)] = DUMP
        self.eeprom[0xA0:0xA0 + len(DUMP_A0)] = DUMP_A0
        self.cid, self.mid, self.awake = cid, mid, awake
        self.sent: list[bytes] = []
        self._queue: list[bytes] = []
        self.closed = False

    def write(self, packet: bytes) -> None:
        assert len(packet) == 16 and packet[15] == p.check(p.REPORT_ID + sum(packet[:15])), "bad checksum"
        self.sent.append(packet)
        cmd, addr, n = packet[0], packet[2] << 8 | packet[3], packet[4]
        if cmd == p.Cmd.GET_STATUS:
            return self._reply(cmd, 0, 1, bytes([int(self.awake), 0xE1, 0x11, 0x2A]))
        if not self.awake:
            return
        if cmd == p.Cmd.GET_EEPROM:
            self._reply(cmd, addr, n, self.eeprom[addr:addr + n])
        elif cmd == p.Cmd.SET_EEPROM:
            self.eeprom[addr:addr + n] = packet[5:5 + n]
            self._reply(cmd, addr, n, b"")
        elif cmd == p.Cmd.GET_CID_MID:
            self._reply(cmd, 0, 3, bytes([self.cid, self.mid, p.check(self.cid + self.mid)]))
        elif cmd == p.Cmd.GET_VERSION:
            self._reply(cmd, 0, 2, b"\x03\x01")
        elif cmd == p.Cmd.GET_BATTERY:
            self._reply(cmd, 0, 2, b"\x64\x00")

    def _reply(self, cmd, addr, n, data):
        r = bytearray(16)
        r[0], r[2], r[3], r[4] = cmd, addr >> 8, addr & 0xFF, n
        r[5:5 + len(data)] = data
        r[15] = p.check(p.REPORT_ID + sum(r[:15]))
        self._queue.append(bytes([p.REPORT_ID]) + bytes(r))

    def read(self, timeout_ms: int):
        return self._queue.pop(0) if self._queue else None

    def close(self):
        self.closed = True

    def writes(self):
        return [s for s in self.sent if s[0] == p.Cmd.SET_EEPROM]
