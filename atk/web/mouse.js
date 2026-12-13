// Mouse driver over a transport. Same rules as atk/mouse.py: allowed commands
// only, whitelisted EEPROM only, validate before writing, verify every write,
// back up before the first change.
import {
  Addr, Cmd, MAX_DATA, MAX_STAGES, build, check, checkedPairs, extraOptions, lookupModel, parse,
} from "./core.js";

export class Asleep extends Error {}

const RATE_BYTES = (spec) => Object.fromEntries(Object.entries(spec.polling_rates).map(([hz, b]) => [b, Number(hz)]));

export class WebHidTransport {
  static filters(spec) {
    return Object.keys(spec.usb.dongles).map((pid) => ({
      vendorId: spec.usb.vendor_id, productId: Number(pid), usagePage: spec.usb.usage_page,
    }));
  }

  // Previously allowed dongle, without a prompt.
  static async reconnect(spec) {
    const devices = await navigator.hid.getDevices();
    const d = devices.find((x) => WebHidTransport.filters(spec).some((f) =>
      x.vendorId === f.vendorId && x.productId === f.productId &&
      x.collections.some((c) => c.usagePage === f.usagePage)));
    return d ? WebHidTransport.open(d) : null;
  }

  // Must run from a click: shows the browser's device picker.
  static async request(spec) {
    const [d] = await navigator.hid.requestDevice({ filters: WebHidTransport.filters(spec) });
    return d ? WebHidTransport.open(d) : null;
  }

  static async open(device) {
    if (!device.opened) await device.open();
    return new WebHidTransport(device);
  }

  constructor(device) {
    this.device = device;
    this.queue = [];
    this.waiter = null;
    device.addEventListener("inputreport", (e) => {
      if (e.reportId !== 0x08) return;
      this.queue.push(new Uint8Array(e.data.buffer, e.data.byteOffset, e.data.byteLength).slice());
      this.waiter?.();
    });
  }

  async write(packet) { await this.device.sendReport(0x08, packet); }

  async read(timeoutMs) {
    if (!this.queue.length && timeoutMs > 0) {
      await new Promise((resolve) => {
        const t = setTimeout(resolve, timeoutMs);
        this.waiter = () => { clearTimeout(t); resolve(); };
      });
      this.waiter = null;
    }
    return this.queue.shift() || null;
  }

  async close() { await this.device.close(); }
}

export class Mouse {
  constructor(spec, transport, { allowUntested = false } = {}) {
    Object.assign(this, { spec, t: transport, allowUntested });
    this.info = null;
    this.sensor = null;
    this.log = [];
    this.backup = null; // set before the first write
    this.lock = Promise.resolve();
  }

  // Serialise transfers: one packet in flight at a time.
  #exclusive(fn) {
    const run = this.lock.then(fn, fn);
    this.lock = run.catch(() => {});
    return run;
  }

  xfer(packet, timeout = 500) {
    return this.#exclusive(async () => {
      while (await this.t.read(0)); // drop stale replies
      await this.t.write(packet);
      this.#log("out", packet);
      const end = performance.now() + timeout;
      while (performance.now() < end) {
        const raw = await this.t.read(Math.max(1, end - performance.now()));
        if (!raw) continue;
        this.#log("in", raw);
        const r = parse(raw);
        if (r && r.cmd === packet[0] && r.addr === ((packet[2] << 8) | packet[3])) return r;
      }
      return null;
    }).then(async (r) => {
      if (r) return r;
      if (packet[0] !== Cmd.GET_STATUS && !(await this.isAwake())) throw new Asleep("The mouse is asleep. Move it to wake it up.");
      throw new Error(`No reply to command 0x${packet[0].toString(16)}`);
    });
  }

  #log(dir, bytes) {
    this.log.push({ t: Date.now(), dir, hex: [...bytes.slice(-16)].map((b) => b.toString(16).padStart(2, "0")).join(" ") });
    if (this.log.length > 400) this.log.shift();
  }

  async isAwake() { return !!(await this.xfer(build(this.spec, Cmd.GET_STATUS))).data[0]; }

  async battery() { return (await this.xfer(build(this.spec, Cmd.GET_BATTERY))).data[0]; }

  async read(addr, length) {
    const out = [];
    for (let i = 0; i < length; i += MAX_DATA) {
      const n = Math.min(MAX_DATA, length - i);
      out.push(...(await this.xfer(build(this.spec, Cmd.GET_EEPROM, addr + i, [], n))).data.slice(0, n));
    }
    return out;
  }

  async getInfo(refresh = false) {
    const d = (await this.xfer(build(this.spec, Cmd.GET_CID_MID))).data;
    if (!this.info || refresh || this.info.cid !== d[0] || this.info.mid !== d[1]) {
      const v = (await this.xfer(build(this.spec, Cmd.GET_VERSION))).data;
      const model = lookupModel(this.spec, d[0], d[1]);
      this.sensor = model?.sensor || null;
      const tested = !!(model && model.sensor.tested);
      this.info = {
        cid: d[0], mid: d[1], model: model?.name || `Unknown mouse (CID ${d[0]}, MID ${d[1]})`,
        sensor: model?.sensor.name || "unknown", images: model?.images || null,
        firmware: `${v[0]}.${v[1]}`, minDpi: model?.sensor.min || 0, maxDpi: model?.sensor.max || 0,
        dpiLed: this.spec.features?.[`${d[0]},${d[1]}`]?.dpi_led ?? true,
        tested, writable: !!(model && model.sensor.supported && (tested || this.allowUntested)),
      };
    }
    return this.info;
  }

  async settings() {
    const [rateByte, count, active] = pairs(await this.read(Addr.REPORT_RATE, 6));
    const rate = RATE_BYTES(this.spec)[rateByte];
    if (!rate || count < 1 || count > MAX_STAGES || active >= count) {
      throw new Error(`Unexpected values in EEPROM: rate ${rateByte}, stages ${count}, active ${active}`);
    }
    await this.getInfo();
    const raw = await this.read(Addr.DPI_STAGES, count * 4);
    const stages = this.sensor?.supported ? chunks(raw, 4).map((s) => this.sensor.decode(s)) : [];
    const colors = chunks(await this.read(Addr.DPI_COLORS, count * 4), 4)
      .map(([r, g, b]) => "#" + [r, g, b].map((v) => v.toString(16).padStart(2, "0")).join(""));
    return { pollingRate: rate, stages, activeStage: active, colors };
  }

  async extras() {
    const out = {};
    for (const e of this.spec.extras) out[e.key] = checkedPairs(await this.read(e.addr, 2))[0];
    return out;
  }

  // Change any subset of settings. Validates everything first, writes only changed bytes.
  async apply({ pollingRate, stages, activeStage, colors, extras } = {}) {
    const info = await this.getInfo();
    if (!info.writable) throw new Error(`${info.model} (${info.sensor}) is read-only: its DPI encoding is untested.`);
    const cur = await this.settings();
    const rate = pollingRate ?? cur.pollingRate;
    if (this.spec.polling_rates[rate] === undefined) throw new Error("Unsupported polling rate");
    const list = (stages ?? cur.stages).map((s) => (Array.isArray(s) ? s : [s, s]));
    if (list.length < 1 || list.length > MAX_STAGES) throw new Error(`Give 1 to ${MAX_STAGES} DPI stages`);
    const stageBytes = list.flatMap(([x, y]) => this.sensor.encode(x, y));
    let active = activeStage ?? cur.activeStage;
    if (activeStage === undefined && active >= list.length) active = list.length - 1;
    if (!Number.isInteger(active) || active < 0 || active >= list.length) throw new Error("Active stage out of range");
    const colorList = [...(colors ?? cur.colors)];
    while (colorList.length < list.length) colorList.push("#ffffff");
    const colorBytes = colorList.slice(0, list.length).flatMap(colorBytesOf);
    const extraWrites = Object.entries(extras || {}).map(([key, value]) => {
      const e = this.spec.extras.find((x) => x.key === key);
      if (!e) throw new Error(`Unknown setting ${key}`);
      if (!extraOptions(this.spec, key, info.sensor).some(([v]) => v === value)) throw new Error(`${e.label} cannot be ${value}`);
      return [e.addr, [value, check(value)]];
    });
    const rateBlock = [this.spec.polling_rates[rate], list.length, active].flatMap((v) => [v, check(v)]);

    if (!this.backup) this.backup = await this.makeBackup();
    await this.#write(Addr.DPI_STAGES, stageBytes);
    await this.#write(Addr.DPI_COLORS, colorBytes);
    await this.#write(Addr.REPORT_RATE, rateBlock);
    for (const [addr, data] of extraWrites) await this.#write(addr, data);
    return this.settings();
  }

  async #write(addr, data) {
    const current = await this.read(addr, data.length);
    for (let i = 0; i < data.length; i += MAX_DATA) {
      const chunk = data.slice(i, i + MAX_DATA);
      if (same(current.slice(i, i + chunk.length), chunk)) continue;
      await this.xfer(build(this.spec, Cmd.SET_EEPROM, addr + i, chunk));
      if (!same(await this.read(addr + i, chunk.length), chunk)) throw new Error(`Write to EEPROM 0x${(addr + i).toString(16)} did not verify`);
    }
  }

  async restore(backup) {
    const info = await this.getInfo(true);
    if (!info.writable) throw new Error(`${info.model} is read-only.`);
    if (backup?.format !== 1) throw new Error("Not a backup file from this app");
    if (backup.cid !== info.cid || backup.mid !== info.mid) throw new Error(`Backup is for ${backup.model}, not ${info.model}`);
    const blocks = rangesForBackup(this.spec).map(([a, b]) => {
      const h = backup.eeprom?.[`0x${a.toString(16).padStart(4, "0")}`];
      if (typeof h !== "string" || !/^([0-9a-f]{2})*$/i.test(h) || h.length !== (b - a) * 2) throw new Error("Backup file is damaged");
      return [a, h.match(/../g).map((x) => parseInt(x, 16))];
    });
    const [rate, count, active] = pairs(blocks[0][1]);
    if (RATE_BYTES(this.spec)[rate] === undefined || count < 1 || count > MAX_STAGES || active >= count) throw new Error("Backup holds invalid settings");
    chunks(blocks[1][1].slice(0, count * 4), 4).forEach((s) => this.sensor.decode(s));
    if (!this.backup) this.backup = await this.makeBackup();
    for (const [a, data] of [blocks[1], blocks[2], blocks[0], ...blocks.slice(3)]) await this.#write(a, data);
    return this.settings();
  }

  async makeBackup() {
    const info = await this.getInfo();
    const eeprom = {};
    for (const [a, b] of rangesForBackup(this.spec)) eeprom[`0x${a.toString(16).padStart(4, "0")}`] = hex(await this.read(a, b - a));
    return { format: 1, model: info.model, cid: info.cid, mid: info.mid, created: new Date().toISOString().slice(0, 19), eeprom };
  }
}

function rangesForBackup(spec) {
  return [[0x00, 0x06], [0x0c, 0x2c], [0x2c, 0x4c], ...spec.extras.map((e) => [e.addr, e.addr + 2])];
}

function pairs(bytes) {
  const v = checkedPairs(bytes);
  if (v.includes(null)) throw new Error("EEPROM check byte mismatch; refusing to continue");
  return v;
}

function colorBytesOf(c) {
  const m = /^#?([0-9a-f]{6})$/i.exec(String(c));
  if (!m) throw new Error(`Color ${c} must look like #rrggbb`);
  const rgb = [0, 2, 4].map((i) => parseInt(m[1].slice(i, i + 2), 16));
  return [...rgb, check(rgb[0] + rgb[1] + rgb[2])];
}

const chunks = (a, n) => Array.from({ length: Math.ceil(a.length / n) }, (_, i) => a.slice(i * n, i * n + n));
const same = (a, b) => a.length === b.length && a.every((v, i) => v === b[i]);
const hex = (a) => a.map((b) => b.toString(16).padStart(2, "0")).join("");
