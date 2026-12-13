import { extraOptions } from "./core.js";
import { FakeDongle } from "./demo.js";
import { Asleep, Mouse, WebHidTransport } from "./mouse.js";

const $ = (id) => document.getElementById(id);
const spec = await (await fetch("atk.json")).json();

let mouse = null;
let info = null;
let saved = null; // { settings, extras } on the mouse
let draft = null;
let busy = false;
let party = false;
const splitRows = new Set();

const clone = (x) => structuredClone(x);
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);

function notify(text, isError = false) {
  const n = $("notice");
  n.textContent = text;
  n.hidden = !text;
  n.classList.toggle("error", isError);
}

function setState(s) {
  $("state").textContent = s;
  $("state").className = `state ${s}`;
}

// ---------- connection ----------

async function attach(transport, demo = false) {
  mouse = new Mouse(spec, transport);
  mouse.demo = demo;
  info = null;
  saved = draft = null;
  $("connect").hidden = true;
  await refresh();
}

$("connect").addEventListener("click", async () => {
  if (!("hid" in navigator)) return startDemo();
  try {
    const t = await WebHidTransport.request(spec);
    if (t) await attach(t);
  } catch (e) { notify(e.message, true); }
});

function startDemo() {
  notify("Demo mode: a simulated ATK F1 Ultimate. Nothing is sent to real hardware.");
  attach(new FakeDongle(), true);
}

if ("hid" in navigator) {
  navigator.hid.addEventListener("disconnect", (e) => {
    if (mouse?.t.device === e.device) {
      mouse = null; info = null; saved = draft = null;
      setState("offline");
      $("connect").hidden = false;
      $("settings").inert = true;
      notify("The dongle was unplugged.");
    }
  });
  const t = await WebHidTransport.reconnect(spec).catch(() => null);
  if (t) await attach(t);
} else {
  $("connect").textContent = "Try the demo";
  notify("This browser cannot talk to USB devices. Use Chrome or Edge, or the Mac app. You can still try the demo.");
}
if (new URLSearchParams(location.search).has("demo") && !mouse) startDemo();

async function refresh() {
  if (!mouse || busy) return;
  try {
    const awake = await mouse.isAwake();
    setState(awake ? "awake" : "asleep");
    if (!awake) {
      if (!info) $("model").textContent = "ATK mouse";
      notify("The mouse is asleep. Move it to wake it up.");
      return;
    }
    if ($("notice").textContent.startsWith("The mouse is asleep")) notify("");
    const fresh = await mouse.getInfo();
    if (fresh !== info) { info = fresh; showInfo(); }
    const battery = await mouse.battery();
    $("battery").hidden = false;
    $("battery-fill").style.width = `${battery}%`;
    $("battery-text").textContent = `${battery}%`;
    if (!draft || same(draft, saved)) {
      saved = { settings: await mouse.settings(), extras: await mouse.extras() };
      draft = clone(saved);
      render();
    }
  } catch (e) {
    if (e instanceof Asleep) setState("asleep");
    notify(e.message, true);
  }
}
setInterval(refresh, 4000);

function showInfo() {
  $("model").textContent = info.model + (mouse.demo ? " (demo)" : "");
  $("meta").textContent = `${info.sensor} sensor, firmware ${info.firmware}` +
    (info.writable ? "" : ". Read-only: this model's DPI encoding is untested");
  $("dpi-range").textContent = info.maxDpi ? `${info.minDpi.toLocaleString()} to ${info.maxDpi.toLocaleString()}` : "";
  $("settings").inert = !info.writable;
  showProduct();
}

// ---------- product image ----------

function showProduct() {
  const box = $("product");
  box.querySelector("img")?.remove();
  $("fallback").toggleAttribute("hidden", false);
  const skins = $("skins");
  skins.replaceChildren();
  skins.hidden = true;
  if (!info.images) return;
  const names = Object.keys(info.images);
  const pick = (name) => {
    box.querySelector("img")?.remove();
    const img = Object.assign(document.createElement("img"), { alt: `${info.model}, ${name.toLowerCase()}`, referrerPolicy: "no-referrer", decoding: "async" });
    img.addEventListener("load", () => { $("fallback").toggleAttribute("hidden", true); });
    img.addEventListener("error", () => { img.remove(); $("fallback").toggleAttribute("hidden", false); }); // ATK moved the file: keep the drawing
    img.src = info.images[name];
    box.prepend(img);
    for (const b of skins.children) b.setAttribute("aria-checked", String(b.dataset.name === name));
    localStorage.setItem("atk-skin", name);
  };
  for (const name of names) {
    const b = button("", "", () => pick(name));
    b.dataset.name = name;
    b.setAttribute("role", "radio");
    b.setAttribute("aria-label", name);
    b.style.background = name === "White" ? "#f4f4f4" : "#111";
    skins.append(b);
  }
  skins.hidden = names.length < 2;
  pick(names.includes(localStorage.getItem("atk-skin")) ? localStorage.getItem("atk-skin") : names[0]);
}

// ---------- settings ----------

function render() {
  if (!draft) return;
  const s = draft.settings;
  const ladder = $("ladder");
  ladder.replaceChildren();
  const logMin = Math.log(info.minDpi || 50), logMax = Math.log(info.maxDpi || 26000);

  s.stages.forEach(([x, y], i) => {
    const li = document.createElement("li");
    li.className = "stage" + (i === s.activeStage ? " active" : "");
    const split = x !== y || splitRows.has(i);

    if (info.dpiLed) {
      const color = Object.assign(document.createElement("input"), { type: "color", className: "dot", value: s.colors[i] || "#ffffff" });
      color.setAttribute("aria-label", `Stage ${i + 1} light color`);
      color.addEventListener("input", () => { s.colors[i] = color.value; changed(); renderChip(); });
      li.append(color);
    } else {
      li.append(Object.assign(document.createElement("span"), { className: "num", textContent: i + 1 }));
    }

    const inputs = document.createElement("div");
    inputs.className = "dpi-inputs";
    inputs.append(dpiInput(x, `Stage ${i + 1} DPI${split ? " X" : ""}`, (v) => { s.stages[i] = split ? [v, s.stages[i][1]] : [v, v]; }));
    if (split) {
      inputs.append(Object.assign(document.createElement("small"), { textContent: "Y" }));
      inputs.append(dpiInput(y, `Stage ${i + 1} DPI Y`, (v) => { s.stages[i] = [s.stages[i][0], v]; }, "y"));
    }

    // Log-scale slider: equal travel per doubling.
    const slider = Object.assign(document.createElement("input"), { type: "range", min: 0, max: 1000, value: Math.round(((Math.log(x) - logMin) / (logMax - logMin)) * 1000) });
    slider.setAttribute("aria-label", `Stage ${i + 1} DPI slider`);
    slider.addEventListener("input", () => {
      const dpi = mouse.sensor.snap(Math.exp(logMin + (slider.value / 1000) * (logMax - logMin)));
      s.stages[i] = split ? [dpi, s.stages[i][1]] : [dpi, dpi];
      inputs.querySelector("input").value = dpi;
      if (i === s.activeStage) renderChip();
      changed();
    });
    slider.addEventListener("change", render);

    const act = button(i === s.activeStage ? "Active" : "Use", "activate", () => { s.activeStage = i; render(); });
    const tools = document.createElement("div");
    tools.className = "row-tools";
    const xy = button("X/Y", "icon-btn", () => {
      if (split) { s.stages[i] = [x, x]; splitRows.delete(i); } else splitRows.add(i);
      render();
    });
    xy.setAttribute("aria-pressed", String(split));
    xy.title = "Separate X and Y DPI";
    const del = button("Remove", "icon-btn", () => {
      s.stages.splice(i, 1); s.colors.splice(i, 1); splitRows.clear();
      s.activeStage = Math.min(s.activeStage, s.stages.length - 1);
      render();
    });
    del.disabled = s.stages.length <= 1;
    tools.append(xy, del);

    li.append(inputs, act, slider, tools);
    ladder.append(li);
  });
  $("add-stage").disabled = s.stages.length >= 8;
  renderRates();
  renderExtras();
  renderChip();
  changed();
}

function dpiInput(value, label, set, cls = "") {
  const el = Object.assign(document.createElement("input"), { type: "number", value, className: cls, min: info.minDpi, max: info.maxDpi, step: 10 });
  el.setAttribute("aria-label", label);
  el.addEventListener("change", () => {
    const want = Math.round(Number(el.value));
    if (!Number.isFinite(want) || want <= 0) { el.value = value; return; }
    const dpi = mouse.sensor.snap(want);
    if (dpi !== want) notify(`${want.toLocaleString()} DPI is not storable on this sensor, using ${dpi.toLocaleString()}.`);
    set(dpi);
    render();
  });
  return el;
}

function button(text, className, onClick) {
  const b = Object.assign(document.createElement("button"), { type: "button", textContent: text, className });
  b.addEventListener("click", onClick);
  return b;
}

function renderRates() {
  const box = $("rates");
  box.replaceChildren();
  for (const hz of Object.keys(spec.polling_rates).map(Number).sort((a, b) => a - b)) {
    const b = button(hz >= 1000 ? `${hz / 1000}K` : String(hz), "", () => { draft.settings.pollingRate = hz; render(); });
    b.setAttribute("role", "radio");
    b.setAttribute("aria-checked", String(draft.settings.pollingRate === hz));
    b.title = `${hz} Hz`;
    box.append(b);
  }
}

function renderExtras() {
  const box = $("extras");
  box.replaceChildren();
  for (const e of spec.extras) {
    const value = draft.extras[e.key];
    if (value === null || value === undefined) continue; // unreadable on this model
    const row = document.createElement("label");
    row.className = "extra";
    const text = document.createElement("span");
    text.textContent = e.label;
    const options = extraOptions(spec, e.key, info.sensor);
    let control;
    if (e.kind === "toggle") {
      control = Object.assign(document.createElement("input"), { type: "checkbox", className: "switch", checked: !!value });
      control.setAttribute("role", "switch");
      control.addEventListener("change", () => { draft.extras[e.key] = control.checked ? 1 : 0; changed(); });
    } else {
      control = document.createElement("select");
      if (!options.some(([v]) => v === value)) {
        // A factory value ATK HUB never offers (lift-off 8 on the F1 Ultimate): keep it, labelled honestly.
        control.append(new Option(`Factory (${value})`, value));
        text.append(Object.assign(document.createElement("span"), { className: "now", textContent: "Factory value; ATK HUB does not say what it means" }));
      }
      for (const [v, label] of options) control.append(new Option(label, v));
      control.value = String(value);
      control.addEventListener("change", () => { draft.extras[e.key] = Number(control.value); changed(); });
    }
    row.append(text, control);
    box.append(row);
  }
}

function renderChip() {
  const s = draft?.settings;
  if (!s?.stages.length) return;
  const chip = $("dpi-chip");
  const text = s.stages[s.activeStage][0].toLocaleString() + " DPI";
  if (chip.textContent !== text) { chip.classList.remove("bump"); void chip.offsetWidth; chip.classList.add("bump"); }
  chip.textContent = text;
  chip.style.setProperty("--chip-color", info.dpiLed ? s.colors[s.activeStage] : "");
}

function countChanges() {
  if (!draft || !saved) return 0;
  const a = saved.settings, b = draft.settings;
  let n = Number(a.pollingRate !== b.pollingRate) + Number(a.activeStage !== b.activeStage);
  for (let i = 0; i < Math.max(a.stages.length, b.stages.length); i++) {
    n += Number(!same(a.stages[i], b.stages[i]) || a.colors[i] !== b.colors[i]);
  }
  for (const k of Object.keys(saved.extras)) n += Number(saved.extras[k] !== draft.extras[k]);
  return n;
}

function changed() {
  const n = countChanges();
  $("changes").textContent = n ? `${n} unsaved change${n > 1 ? "s" : ""}` : "No changes";
  $("save").disabled = $("revert").disabled = !n || busy;
}

$("add-stage").addEventListener("click", () => {
  const s = draft.settings;
  const dpi = mouse.sensor.snap(s.stages.at(-1)[0] * 2);
  s.stages.push([dpi, dpi]);
  s.colors.push("#ffffff");
  render();
});

$("revert").addEventListener("click", () => { draft = clone(saved); splitRows.clear(); render(); notify(""); });

$("save").addEventListener("click", async () => {
  busy = true; changed();
  $("save").textContent = "Saving";
  try {
    const changedExtras = Object.fromEntries(Object.entries(draft.extras).filter(([k, v]) => saved.extras[k] !== v));
    const settings = await mouse.apply({ ...draft.settings, extras: changedExtras });
    if (mouse.backup && !mouse.demo) localStorage.setItem(`atk-backup-${info.cid}-${info.mid}`, JSON.stringify(mouse.backup));
    saved = { settings, extras: await mouse.extras() };
    draft = clone(saved);
    notify("Saved to the mouse and verified.");
  } catch (e) {
    notify(e.message, true);
  } finally {
    busy = false;
    $("save").textContent = "Save to mouse";
    render();
  }
});

// ---------- mouse viewer ----------

const pad = $("pad");
const trace = $("trace");
const tctx = trace.getContext("2d");
let clicks = 0, wheel = 0, speed = 0, pos = null, lastMove = performance.now();

function sizeCanvas(c) {
  const r = c.getBoundingClientRect();
  c.width = r.width * devicePixelRatio;
  c.height = r.height * devicePixelRatio;
}
sizeCanvas(trace);
addEventListener("resize", () => { sizeCanvas(trace); sizeCanvas($("sketch")); });

document.addEventListener("mousedown", (e) => {
  $(`b${e.button}`)?.classList.add("on");
  $("clicks").textContent = ++clicks;
  if (pad.contains(e.target) && e.button > 0) e.preventDefault();
});
document.addEventListener("mouseup", (e) => {
  $(`b${e.button}`)?.classList.remove("on");
  if (pad.contains(e.target) && e.button >= 3) e.preventDefault(); // keep back/forward from navigating
});
pad.addEventListener("auxclick", (e) => e.preventDefault());
pad.addEventListener("contextmenu", (e) => e.preventDefault());
addEventListener("blur", () => document.querySelectorAll(".zone.on").forEach((el) => el.classList.remove("on")));

let wheelOffset = 0, wheelTimer = 0;
pad.addEventListener("wheel", (e) => {
  e.preventDefault();
  const tick = Math.sign(e.deltaY);
  wheel += tick;
  wheelOffset = (wheelOffset + tick * 3 + 6) % 6;
  $("wheel").textContent = wheel;
  $("wheel-ticks").style.transform = `translateY(${wheelOffset}px)`;
  $("b1").classList.add("on");
  clearTimeout(wheelTimer);
  wheelTimer = setTimeout(() => $("b1").classList.remove("on"), 120);
}, { passive: false });

document.addEventListener("pointermove", (e) => {
  const now = performance.now();
  speed = speed * 0.85 + (Math.hypot(e.movementX, e.movementY) / Math.max(1, now - lastMove)) * 1000 * 0.15;
  lastMove = now;
  const r = trace.getBoundingClientRect();
  const p = { x: (e.clientX - r.left) * devicePixelRatio, y: (e.clientY - r.top) * devicePixelRatio };
  const inside = e.clientX >= r.left && e.clientX <= r.right && e.clientY >= r.top && e.clientY <= r.bottom;
  if (inside && pos) {
    tctx.strokeStyle = party ? `hsl(${(now / 4) % 360} 90% 60%)` : getComputedStyle(document.documentElement).getPropertyValue("--live");
    tctx.lineWidth = 2 * devicePixelRatio;
    tctx.lineCap = "round";
    tctx.beginPath(); tctx.moveTo(pos.x, pos.y); tctx.lineTo(p.x, p.y); tctx.stroke();
  }
  pos = inside ? p : null;
});

(function fade() {
  tctx.globalCompositeOperation = "destination-out";
  tctx.fillStyle = "rgb(0 0 0 / 0.07)";
  tctx.fillRect(0, 0, trace.width, trace.height);
  tctx.globalCompositeOperation = "source-over";
  speed *= 0.96;
  $("speed").textContent = Math.round(speed).toLocaleString();
  requestAnimationFrame(fade);
})();

// ---------- tabs ----------

const tabs = [...document.querySelectorAll('[role="tab"]')];
tabs.forEach((tab, i) => {
  tab.addEventListener("click", () => select(tab));
  tab.addEventListener("keydown", (e) => {
    const d = { ArrowRight: 1, ArrowLeft: -1 }[e.key];
    if (d) { const t = tabs[(i + d + tabs.length) % tabs.length]; select(t); t.focus(); }
  });
});
function select(tab) {
  for (const t of tabs) {
    t.setAttribute("aria-selected", String(t === tab));
    t.tabIndex = t === tab ? 0 : -1;
    $(t.getAttribute("aria-controls")).hidden = t !== tab;
  }
  if (tab.id === "tab-draw") sizeCanvas($("sketch"));
}

// ---------- polling rate test ----------

{
  const target = $("rate-target");
  let count = 0, peak = 0;
  const evt = "onpointerrawupdate" in window ? "pointerrawupdate" : "pointermove";
  target.addEventListener(evt, (e) => { count += Math.max(1, e.getCoalescedEvents?.().length || 0); });
  setInterval(() => {
    const hz = count * 4; count = 0;
    peak = Math.max(peak, hz);
    $("rate-now").textContent = hz.toLocaleString();
    $("rate-peak").textContent = `peak ${peak.toLocaleString()} Hz`;
  }, 250);
}

// ---------- click test ----------

{
  const target = $("click-target");
  let start = 0, n = 0, last = 0, chatter = 0, timer = null;
  target.addEventListener("mousedown", (e) => {
    if (e.button !== 0) return;
    const now = performance.now();
    if (!timer) {
      start = now; n = 0; chatter = 0; last = 0;
      timer = setTimeout(() => { timer = null; target.textContent = "Start again"; $("cps").textContent = (n / 5).toFixed(1); }, 5000);
    }
    if (last && now - last < 30) chatter++;
    last = now; n++;
    target.textContent = `${n} clicks`;
    $("cps").textContent = (n / Math.max(0.2, (now - start) / 1000)).toFixed(1);
    $("chatter").textContent = chatter ? `${chatter} click${chatter > 1 ? "s" : ""} under 30 ms apart: possible chatter` : "No chatter seen";
  });
}

// ---------- true DPI ----------

{
  const btn = $("dpi-start");
  let counts = 0, measuring = false;
  btn.addEventListener("click", async () => {
    if (measuring) return document.exitPointerLock();
    counts = 0;
    try {
      await btn.requestPointerLock({ unadjustedMovement: true });
    } catch {
      await btn.requestPointerLock();
      notify("Raw input is not available in this browser, so pointer acceleration can skew the result. Turn it off for an accurate reading.");
    }
  });
  document.addEventListener("pointerlockchange", () => {
    measuring = document.pointerLockElement === btn;
    btn.textContent = measuring ? "Click to stop" : "Start";
    if (!measuring && counts) {
      $("dpi-result").textContent = Math.round(Math.abs(counts) / (Number($("dpi-distance").value) / 2.54)).toLocaleString();
    }
  });
  document.addEventListener("mousemove", (e) => {
    if (!measuring) return;
    counts += e.movementX;
    $("dpi-counts").textContent = `${Math.abs(counts).toLocaleString()} counts`;
  });
}

// ---------- sketch ----------

{
  const c = $("sketch");
  const ctx = c.getContext("2d");
  let last = null;
  const at = (e) => { const r = c.getBoundingClientRect(); return { x: (e.clientX - r.left) * devicePixelRatio, y: (e.clientY - r.top) * devicePixelRatio }; };
  c.addEventListener("contextmenu", (e) => { e.preventDefault(); ctx.clearRect(0, 0, c.width, c.height); });
  c.addEventListener("pointerdown", (e) => { if (e.button === 0) { c.setPointerCapture(e.pointerId); last = at(e); } });
  c.addEventListener("pointerup", () => { last = null; });
  c.addEventListener("pointermove", (e) => {
    if (!last) return;
    const css = getComputedStyle(document.documentElement);
    for (const ev of e.getCoalescedEvents?.() || [e]) {
      const p = at(ev);
      ctx.strokeStyle = party ? `hsl(${(performance.now() / 4) % 360} 90% 50%)` : css.getPropertyValue("--ink");
      ctx.lineWidth = 2 * devicePixelRatio;
      ctx.beginPath(); ctx.moveTo(last.x, last.y); ctx.lineTo(p.x, p.y); ctx.stroke();
      ctx.fillStyle = css.getPropertyValue("--accent");
      ctx.fillRect(p.x - 1.5, p.y - 1.5, 3, 3); // one dot per report shows sample spacing
      last = p;
    }
  });
}

// ---------- backup ----------

$("backup").addEventListener("click", async () => {
  if (!mouse) return notify("Connect the dongle first.", true);
  try {
    const data = await mouse.makeBackup();
    const a = Object.assign(document.createElement("a"), {
      href: URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: "application/json" })),
      download: `atk-backup-${data.created.replaceAll(":", "")}.json`,
    });
    a.click();
    URL.revokeObjectURL(a.href);
  } catch (e) { notify(e.message, true); }
});

$("restore").addEventListener("change", async (e) => {
  const file = e.target.files[0];
  e.target.value = "";
  if (!file || !mouse) return;
  try {
    const backup = JSON.parse(await file.text());
    if (!confirm(`Restore settings for ${backup.model} saved ${backup.created}?`)) return;
    busy = true;
    const settings = await mouse.restore(backup);
    saved = { settings, extras: await mouse.extras() };
    draft = clone(saved);
    render();
    notify("Backup restored and verified.");
  } catch (err) { notify(err.message, true); } finally { busy = false; }
});

// ---------- hidden things ----------

{
  // Konami code: party mode. Visual only, nothing is sent to the mouse.
  const code = ["ArrowUp", "ArrowUp", "ArrowDown", "ArrowDown", "ArrowLeft", "ArrowRight", "ArrowLeft", "ArrowRight", "b", "a"];
  let i = 0;
  addEventListener("keydown", (e) => {
    i = e.key === code[i] ? i + 1 : e.key === code[0] ? 1 : 0;
    if (i === code.length) {
      i = 0;
      party = !party;
      document.body.classList.toggle("party", party);
      notify(party ? "Party mode on. Only the screen changed, the mouse did not." : "Party mode off.");
    }
  });
}

// Triple-click the logo: packet log.
$("logo").addEventListener("click", (e) => {
  if (e.detail !== 3) return;
  const log = mouse?.log || [];
  $("log").textContent = log.map((l) => `${new Date(l.t).toLocaleTimeString()}  ${l.dir === "out" ? ">" : "<"}  ${l.hex}`).join("\n") || "No packets yet.";
  $("log-dialog").showModal();
});
