// Protocol, DPI encoding and model lookup. Pure functions over the shared spec
// (atk.json), mirrored by atk/protocol.py, atk/dpi.py and the Swift ATKCore.

export const REPORT_ID = 0x08;
export const Cmd = {
  GET_STATUS: 0x03, GET_BATTERY: 0x04, SET_EEPROM: 0x07, GET_EEPROM: 0x08,
  GET_CID_MID: 0x10, GET_VERSION: 0x12,
};
export const Addr = { REPORT_RATE: 0x00, DPI_STAGES: 0x0c, DPI_COLORS: 0x2c };
export const MAX_STAGES = 8;
export const MAX_DATA = 10;

export const check = (v) => (0x55 - v) & 0xff;

export function writableRanges(spec) {
  return [
    [Addr.REPORT_RATE, Addr.REPORT_RATE + 6],
    [Addr.DPI_STAGES, Addr.DPI_STAGES + MAX_STAGES * 4],
    [Addr.DPI_COLORS, Addr.DPI_COLORS + MAX_STAGES * 4],
    ...spec.extras.map((e) => [e.addr, e.addr + 2]),
  ];
}

// 16-byte packet without the report ID.
export function build(spec, cmd, addr = 0, data = [], length = data.length) {
  if (!Object.values(Cmd).includes(cmd)) throw new Error(`command ${cmd} is not allowed`);
  if (data.length > MAX_DATA) throw new Error("too many data bytes");
  if (cmd === Cmd.SET_EEPROM &&
      !writableRanges(spec).some(([s, e]) => s <= addr && addr + data.length <= e)) {
    throw new Error(`EEPROM 0x${addr.toString(16)} is not writable`);
  }
  const p = new Uint8Array(16);
  p[0] = cmd; p[2] = addr >> 8; p[3] = addr & 0xff; p[4] = length;
  p.set(data, 5);
  p[15] = check(REPORT_ID + p.slice(0, 15).reduce((a, b) => a + b, 0));
  return p;
}

export function parse(raw) {
  const b = raw.length === 17 && raw[0] === REPORT_ID ? raw.slice(1) : raw;
  if (b.length !== 16) return null;
  if (b[15] !== check(REPORT_ID + b.slice(0, 15).reduce((a, c) => a + c, 0))) return null;
  return { cmd: b[0], addr: (b[2] << 8) | b[3], length: b[4], data: b.slice(5, 15) };
}

export function checkedPairs(bytes) {
  const out = [];
  for (let i = 0; i + 1 < bytes.length; i += 2) out.push(bytes[i + 1] === check(bytes[i]) ? bytes[i] : null);
  return out;
}

// ---------- DPI ----------

const HIGH = 0b10, DOUBLE = 0b01;
const round = (d, step) => Math.floor(d / step + 0.5) * step;

function tableFamily(table) {
  const reverse = new Map(table.map((v, i) => [v, (i + 1) * 50]));
  return {
    snap: (d) => round(d, 50),
    encode: (d) => [table[d / 50 - 1], 0],
    decode: (i, f) => {
      if (!reverse.has(i)) throw new Error(`register value ${i} is not in the table`);
      return reverse.get(i) * (f & HIGH ? 2 : 1);
    },
  };
}

export function families(spec) {
  return {
    ultra: {
      snap: (d) => (d <= 10000 ? round(d, 10) : d <= 30000 ? Math.max(10050, round(d, 50)) : round(d, 100)),
      encode: (d) => (d <= 10000 ? [d / 10 - 1, 0] : d <= 30000 ? [(d - 10050) / 50, HIGH] : [(d / 2 - 10050) / 50, HIGH | DOUBLE]),
      decode: (i, f) => (!(f & HIGH) ? (i + 1) * 10 : (i * 50 + 10050) * (f & DOUBLE ? 2 : 1)),
    },
    step50: {
      snap: (d) => (d <= 30000 ? round(d, 50) : round(d, 100)),
      encode: (d) => (d <= 30000 ? [d / 50 - 1, 0] : [d / 100 - 1, DOUBLE]),
      decode: (i, f) => (i + 1) * 50 * (f & DOUBLE ? 2 : 1),
    },
    core: {
      snap: (d) => round(d, 50),
      encode: (d) => [d / 50 - 1, 0],
      decode: (i, f) => (i + 1) * (f & HIGH ? 100 : 50) * (f & DOUBLE ? 2 : 1),
    },
    table_a: tableFamily(spec.tables.table_a),
    table_b: tableFamily(spec.tables.table_b),
  };
}

export class Sensor {
  constructor(spec, name) {
    const s = spec.sensors[name];
    if (!s) throw new Error(`unknown sensor ${name}`);
    Object.assign(this, { name, min: s.min, max: s.max, tested: s.tested });
    this.family = s.family ? families(spec)[s.family] : null;
  }

  get supported() { return !!this.family; }

  snap(dpi) {
    this.#require();
    return this.family.snap(Math.min(Math.max(Math.round(dpi), this.min), this.max));
  }

  encode(x, y = x) {
    this.#require();
    const axes = [x, y].map((d) => {
      if (!Number.isInteger(d) || d < this.min || d > this.max) throw new Error(`${d} DPI is outside ${this.min}-${this.max} for ${this.name}`);
      if (this.family.snap(d) !== d) throw new Error(`${this.name} cannot store ${d} DPI; nearest is ${this.family.snap(d)}`);
      return this.family.encode(d);
    });
    const [[xi, xf], [yi, yf]] = axes;
    const ex = ((yi >> 8) & 3) << 6 | yf << 4 | ((xi >> 8) & 3) << 2 | xf;
    const stage = [xi & 0xff, yi & 0xff, ex];
    stage.push(check(stage[0] + stage[1] + stage[2]));
    const [dx, dy] = this.decode(stage);
    if (dx !== x || dy !== y) throw new Error(`${this.name} encoding of ${x}x${y} does not round-trip`);
    return stage;
  }

  decode([x, y, ex, chk]) {
    this.#require();
    if (chk !== check(x + y + ex)) throw new Error("DPI stage check byte mismatch");
    return [this.family.decode(((ex >> 2) & 3) << 8 | x, ex & 3),
            this.family.decode(((ex >> 6) & 3) << 8 | y, (ex >> 4) & 3)];
  }

  #require() {
    if (!this.family) throw new Error(`DPI encoding for ${this.name} is not supported`);
  }
}

export function lookupModel(spec, cid, mid) {
  const row = spec.models.find(([c, m]) => c === cid && m === mid);
  if (!row) return null;
  const [, , sensor, name, image] = row;
  return { name, sensor: new Sensor(spec, sensor), images: image ? spec.images[image] : null };
}

export function extraOptions(spec, key, sensorName) {
  const e = spec.extras.find((x) => x.key === key);
  if (!e) throw new Error(`unknown setting ${key}`);
  if (e.kind === "toggle") return [[0, "Off"], [1, "On"]];
  const only = e.only || {};
  return e.options.filter(([v]) => !only[v] || only[v].includes(sensorName));
}
