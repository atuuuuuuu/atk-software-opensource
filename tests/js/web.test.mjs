import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { Cmd, Sensor, build, check, extraOptions, lookupModel, parse } from "../../atk/web/core.js";
import { FakeDongle } from "../../atk/web/demo.js";
import { Asleep, Mouse } from "../../atk/web/mouse.js";

const spec = JSON.parse(readFileSync(new URL("../../atk/web/atk.json", import.meta.url)));
const hex = (a) => [...a].map((b) => b.toString(16).padStart(2, "0")).join("");

test("packet matches ATK HUB capture", () => {
  assert.equal(hex(build(spec, Cmd.GET_EEPROM, 0x60, [], 8)), "080000600800000000000000000000dd");
  assert.equal(parse(Buffer.from("1000000003022a2900000000000000e5", "hex")).data[1], 42);
  assert.equal(parse(Buffer.from("1000000003022a290000000000000000", "hex")), null);
  assert.throws(() => build(spec, 0x09));
  assert.throws(() => build(spec, Cmd.SET_EEPROM, 0x60, [1, 0x54]));
});

test("DPI vectors shared with Python", () => {
  for (const [name, dpi, bytes] of spec.dpi_vectors) {
    const s = new Sensor(spec, name);
    assert.equal(hex(s.encode(dpi)), bytes, `${name} ${dpi}`);
    assert.deepEqual(s.decode(Buffer.from(bytes, "hex")), [dpi, dpi]);
  }
  const ultra = new Sensor(spec, "PAW3950Ultra");
  assert.equal(ultra.snap(10020), 10050);
  assert.throws(() => ultra.encode(1234 * 100));
  assert.throws(() => new Sensor(spec, "PAW3955MASTER").encode(800), /not supported/);
});

test("model lookup and extra options", () => {
  const m = lookupModel(spec, 2, 42);
  assert.equal(m.name, "ATK F1 Ultimate");
  assert.match(m.images.Black, /^https:\/\/bpcdn\.atkgear\.com\//);
  assert.deepEqual(extraOptions(spec, "lift_off", "PAW3950Ultra").map(([v]) => v), [1, 2]);
  assert.deepEqual(extraOptions(spec, "lift_off", "PAW3950").map(([v]) => v), [1, 2, 3]);
});

test("reads real settings", async () => {
  const m = new Mouse(spec, new FakeDongle());
  const s = await m.settings();
  assert.equal(s.pollingRate, 1000);
  assert.deepEqual(s.stages, [[400, 400], [800, 800], [1000, 1000], [1600, 1600]]);
  assert.equal(s.activeStage, 2);
  assert.deepEqual(s.colors, ["#ff0000", "#00ff00", "#0000ff", "#ff00ff"]);
  assert.deepEqual(await m.extras(), { lift_off: 8, debounce: 4, motion_sync: 1, angle_snapping: 1, ripple_control: 1, corded_mode: 0 });
  assert.equal(await m.battery(), 100);
});

test("apply writes, verifies, backs up first", async () => {
  const d = new FakeDongle();
  const m = new Mouse(spec, d);
  const s = await m.apply({ pollingRate: 8000, stages: [400, [1600, 800]], activeStage: 1, extras: { motion_sync: 0, debounce: 8 } });
  assert.equal(s.pollingRate, 8000);
  assert.deepEqual(s.stages, [[400, 400], [1600, 800]]);
  assert.equal((await m.extras()).debounce, 8);
  assert.equal(m.backup.eeprom["0x0000"], "015404510253");
  await m.restore(m.backup);
  assert.deepEqual((await m.settings()).stages.length, 4);
});

test("bad input writes nothing", async () => {
  for (const bad of [{ pollingRate: 3000 }, { stages: [] }, { stages: [1234] }, { activeStage: 9 },
    { colors: ["red"] }, { extras: { debounce: 3 } }, { extras: { lift_off: 3 } }, { extras: { nope: 1 } }]) {
    const d = new FakeDongle();
    await assert.rejects(new Mouse(spec, d).apply(bad), undefined, JSON.stringify(bad));
    assert.equal(d.writes().length, 0, JSON.stringify(bad));
  }
});

test("untested model is read-only, sleeping mouse reports Asleep", async () => {
  const d = new FakeDongle({ mid: 36 });
  await assert.rejects(new Mouse(spec, d).apply({ pollingRate: 2000 }), /read-only/);
  assert.equal(d.writes().length, 0);
  await assert.rejects(new Mouse(spec, new FakeDongle({ awake: false })).settings(), Asleep);
});
