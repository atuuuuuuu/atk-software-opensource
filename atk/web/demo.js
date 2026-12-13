// A fake 8K dongle with an ATK F1 Ultimate behind it, built from a real EEPROM
// dump. Powers the demo mode (no hardware) and the JS tests.
import { Cmd, check } from "./core.js";

const DUMP = "01540451025300550055084d272700074f4f00b76363008f9f9f00173f3f44933f3f44933f3f4493" +
  "3f3f4493ff00005600ff00560000ff56ff00ff57ff00ff57ff00ff57ff00ff57ff00ff57025380d5";
const DUMP_A0 = "01ff00ff070946005504510154064f0154015400550055064f00550a4b0055015400";
const bytes = (h) => Uint8Array.from(h.match(/../g), (x) => parseInt(x, 16));

export class FakeDongle {
  constructor({ cid = 2, mid = 42, awake = true } = {}) {
    this.eeprom = new Uint8Array(0x200);
    this.eeprom.set(bytes(DUMP));
    this.eeprom.set(bytes(DUMP_A0), 0xa0);
    Object.assign(this, { cid, mid, awake, sent: [], queue: [] });
  }

  reply(cmd, addr, n, data) {
    const r = new Uint8Array(16);
    r[0] = cmd; r[2] = addr >> 8; r[3] = addr & 0xff; r[4] = n; r.set(data, 5);
    r[15] = check(8 + r.slice(0, 15).reduce((a, b) => a + b, 0));
    this.queue.push(r);
  }

  async write(p) {
    if (p[15] !== check(8 + p.slice(0, 15).reduce((a, b) => a + b, 0))) throw new Error("bad checksum");
    this.sent.push(p);
    const [cmd, , hi, lo, n] = p;
    const addr = (hi << 8) | lo;
    if (cmd === Cmd.GET_STATUS) return this.reply(cmd, 0, 1, [+this.awake]);
    if (!this.awake) return;
    if (cmd === Cmd.GET_EEPROM) this.reply(cmd, addr, n, this.eeprom.slice(addr, addr + n));
    else if (cmd === Cmd.SET_EEPROM) { this.eeprom.set(p.slice(5, 5 + n), addr); this.reply(cmd, addr, n, []); }
    else if (cmd === Cmd.GET_CID_MID) this.reply(cmd, 0, 3, [this.cid, this.mid, check(this.cid + this.mid)]);
    else if (cmd === Cmd.GET_VERSION) this.reply(cmd, 0, 2, [3, 1]);
    else if (cmd === Cmd.GET_BATTERY) this.reply(cmd, 0, 2, [100, 0]);
  }

  async read() { return this.queue.shift() || null; }
  async close() {}
  writes() { return this.sent.filter((p) => p[0] === Cmd.SET_EEPROM); }
}
