const $ = (id) => document.getElementById(id);

// ---------- API ----------

async function api(path, { method = "GET", body } = {}) {
  const res = await fetch(path, {
    method,
    headers: body === undefined ? {} : { "Content-Type": "application/json", "X-ATK": "1" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const data = await res.json().catch(() => ({ error: `Server answered ${res.status}` }));
  if (!res.ok) throw Object.assign(new Error(data.error || res.statusText), { status: res.status });
  return data;
}

function notify(text, isError = false) {
  const n = $("notice");
  n.textContent = text;
  n.hidden = !text;
  n.classList.toggle("error", isError);
}

// ---------- device state ----------

let status = null; // last /api/status
let saved = null; // settings on the mouse
let draft = null; // settings being edited
let busy = false;

const clone = (s) => JSON.parse(JSON.stringify(s));
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);

async function refresh() {
  if (busy) return;
  try {
    status = await api("/api/status");
    const { info, awake, battery, settings } = status;
    setState(awake ? "awake" : "asleep");
    if (!info) {
      $("model").textContent = "ATK mouse";
      notify("The mouse is asleep. Move it to wake it up.");
      return;
    }
    $("model").textContent = info.model;
    $("meta").textContent = `${info.sensor} sensor, firmware ${info.firmware}, ${info.dongle}` +
      (info.writable ? "" : ". Read-only: this model's DPI encoding is untested");
    $("dpi-range").textContent = `${info.min_dpi.toLocaleString()} to ${info.max_dpi.toLocaleString()}`;
    setState(awake ? "awake" : "asleep");
    $("battery").hidden = battery == null;
    if (battery != null) {
      $("battery-fill").style.width = `${battery}%`;
      $("battery-text").textContent = `${battery}%`;
    }
    if (settings && (!draft || same(draft, saved))) {
      saved = settings;
      draft = clone(settings);
      render();
    }
    if (!awake) notify("The mouse is asleep. Move it to wake it up.");
    else if ($("notice").textContent.startsWith("The mouse is asleep")) notify("");
  } catch (e) {
    setState("offline");
    notify(e.message, true);
  }
}

function setState(s) {
  const el = $("state");
  el.textContent = s;
  el.className = `state ${s}`;
}

// ---------- DPI ladder ----------

function render() {
  if (!draft) return;
  const writable = status?.info.writable;
  const max = status?.info.max_dpi || 1;
  const ladder = $("ladder");
  ladder.replaceChildren();
  draft.stages.forEach(([x, y], i) => {
    const li = document.createElement("li");
    li.className = "stage" + (i === draft.active_stage ? " active" : "");
    const split = x !== y || splitRows.has(i);

    const color = Object.assign(document.createElement("input"), { type: "color", value: draft.colors[i] || "#ffffff" });
    color.setAttribute("aria-label", `Stage ${i + 1} light color`);
    color.addEventListener("input", () => { draft.colors[i] = color.value; changed(); renderMouseDpi(); });

    const inputs = document.createElement("div");
    inputs.className = "dpi-inputs";
    const xIn = dpiInput(x, `Stage ${i + 1} DPI${split ? " X" : ""}`, (v) => {
      draft.stages[i] = split ? [v, draft.stages[i][1]] : [v, v];
    });
    inputs.append(xIn);
    if (split) {
      inputs.append(dpiInput(y, `Stage ${i + 1} DPI Y`, (v) => { draft.stages[i] = [draft.stages[i][0], v]; }, "y"));
    }

    const actions = document.createElement("div");
    actions.className = "row-actions";
    const xy = button("X/Y", "icon-btn", () => {
      if (split) { draft.stages[i] = [x, x]; splitRows.delete(i); } else splitRows.add(i);
      render();
    });
    xy.setAttribute("aria-pressed", String(split));
    xy.title = "Separate X and Y DPI";
    const del = button("Remove", "icon-btn", () => {
      draft.stages.splice(i, 1);
      draft.colors.splice(i, 1);
      splitRows.clear();
      draft.active_stage = Math.min(draft.active_stage, draft.stages.length - 1);
      render(); changed();
    });
    del.disabled = draft.stages.length <= 1;
    actions.append(xy, del);

    const act = button(i === draft.active_stage ? "Active" : "Use", "activate", () => {
      draft.active_stage = i; render(); changed();
    });

    const fill = document.createElement("span");
    fill.className = "bar-fill";
    fill.style.width = `${Math.max(2, (Math.log(Math.max(x, y)) / Math.log(max)) * 100)}%`;
    li.style.setProperty("--stage-color", draft.colors[i] || "#2b47f0");

    li.append(color, inputs, act, actions, fill);
    for (const el of li.querySelectorAll("input, button")) el.disabled ||= !writable;
    ladder.append(li);
  });
  $("add-stage").disabled = !writable || draft.stages.length >= (status?.max_stages || 8);
  renderRates(writable);
  renderMouseDpi();
  changed();
}

const splitRows = new Set();

function dpiInput(value, label, set, cls = "") {
  const el = Object.assign(document.createElement("input"), { type: "number", value, className: cls, step: 10 });
  el.min = status?.info.min_dpi;
  el.max = status?.info.max_dpi;
  el.setAttribute("aria-label", label);
  el.addEventListener("change", async () => {
    const want = Math.round(Number(el.value));
    if (!Number.isFinite(want) || want <= 0) { el.value = value; return; }
    try {
      const { dpi } = await api(`/api/snap?dpi=${want}`);
      if (dpi !== want) notify(`${want.toLocaleString()} DPI is not storable on this sensor, using ${dpi.toLocaleString()}.`);
      set(dpi);
      render();
    } catch (e) { notify(e.message, true); el.value = value; }
  });
  return el;
}

function button(text, className, onClick) {
  const b = Object.assign(document.createElement("button"), { type: "button", textContent: text, className });
  b.addEventListener("click", onClick);
  return b;
}

function renderRates(writable) {
  const box = $("rates");
  box.replaceChildren();
  for (const hz of status?.polling_rates || []) {
    const b = button(hz >= 1000 ? `${hz / 1000}K` : String(hz), "", () => { draft.polling_rate = hz; render(); });
    b.setAttribute("role", "radio");
    b.setAttribute("aria-checked", String(draft.polling_rate === hz));
    b.title = `${hz} Hz`;
    b.disabled = !writable;
    box.append(b);
  }
}

function renderMouseDpi() {
  const t = $("mouse-dpi");
  if (!draft?.stages.length) return;
  const [x] = draft.stages[draft.active_stage];
  t.textContent = x.toLocaleString();
  t.style.fill = draft.colors[draft.active_stage] || "#e4e7ec";
}

function changed() {
  const n = draft && saved ? countChanges(saved, draft) : 0;
  $("changes").textContent = n ? `${n} unsaved change${n > 1 ? "s" : ""}` : "No changes";
  $("save").disabled = $("revert").disabled = !n || busy;
}

function countChanges(a, b) {
  let n = Number(a.polling_rate !== b.polling_rate) + Number(a.active_stage !== b.active_stage);
  const len = Math.max(a.stages.length, b.stages.length);
  for (let i = 0; i < len; i++) {
    n += Number(!same(a.stages[i], b.stages[i]) || a.colors[i] !== b.colors[i]);
  }
  return n;
}

$("add-stage").addEventListener("click", async () => {
  const last = draft.stages.at(-1)[0];
  const { dpi } = await api(`/api/snap?dpi=${last * 2}`);
  draft.stages.push([dpi, dpi]);
  draft.colors.push("#ffffff");
  render();
});

$("revert").addEventListener("click", () => { draft = clone(saved); splitRows.clear(); render(); notify(""); });

$("save").addEventListener("click", async () => {
  busy = true; changed();
  $("save").textContent = "Saving";
  try {
    saved = await api("/api/settings", { method: "PUT", body: draft });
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
let clicks = 0, wheel = 0, wheelOffset = 0, speed = 0;
let pos = null, lastMove = performance.now();

function sizeCanvas(c) {
  const r = c.getBoundingClientRect();
  c.width = r.width * devicePixelRatio;
  c.height = r.height * devicePixelRatio;
}
sizeCanvas(trace);
addEventListener("resize", () => { sizeCanvas(trace); sizeCanvas($("sketch")); });

document.addEventListener("mousedown", (e) => {
  $(`b${e.button}`)?.classList.add("on");
  clicks++; $("clicks").textContent = clicks;
  if (pad.contains(e.target) && e.button > 0) e.preventDefault();
});
document.addEventListener("mouseup", (e) => {
  $(`b${e.button}`)?.classList.remove("on");
  if (pad.contains(e.target) && e.button >= 3) e.preventDefault(); // keep back/forward from navigating
});
pad.addEventListener("auxclick", (e) => e.preventDefault());
pad.addEventListener("contextmenu", (e) => e.preventDefault());
addEventListener("blur", () => document.querySelectorAll("#mouse .on").forEach((el) => el.classList.remove("on")));

pad.addEventListener("wheel", (e) => {
  e.preventDefault();
  const ticks = Math.sign(e.deltaY);
  wheel += ticks; wheelOffset = (wheelOffset + ticks * 5) % 10;
  $("wheel").textContent = wheel;
  $("wheel-ticks").setAttribute("transform", `translate(0 ${wheelOffset})`);
  $("b1").classList.add("on");
  clearTimeout(pad._wt);
  pad._wt = setTimeout(() => $("b1").classList.remove("on"), 120);
}, { passive: false });

document.addEventListener("pointermove", (e) => {
  const now = performance.now();
  const dist = Math.hypot(e.movementX, e.movementY);
  speed = speed * 0.85 + (dist / Math.max(1, now - lastMove)) * 1000 * 0.15;
  lastMove = now;
  const r = trace.getBoundingClientRect();
  const p = { x: (e.clientX - r.left) * devicePixelRatio, y: (e.clientY - r.top) * devicePixelRatio };
  const inside = e.clientX >= r.left && e.clientX <= r.right && e.clientY >= r.top && e.clientY <= r.bottom;
  if (inside && pos) {
    tctx.strokeStyle = party ? `hsl(${now / 4 % 360} 90% 60%)` : "#0e9f7e";
    tctx.lineWidth = 2 * devicePixelRatio;
    tctx.lineCap = "round";
    tctx.beginPath(); tctx.moveTo(pos.x, pos.y); tctx.lineTo(p.x, p.y); tctx.stroke();
  }
  pos = inside ? p : null;
});

(function fade() {
  tctx.fillStyle = "rgb(24 32 44 / 0.08)";
  tctx.fillRect(0, 0, trace.width, trace.height);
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
  target.addEventListener(evt, (e) => { count += e.getCoalescedEvents ? Math.max(1, e.getCoalescedEvents().length) : 1; });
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
      timer = setTimeout(() => {
        timer = null;
        target.textContent = "Start again";
        $("cps").textContent = (n / 5).toFixed(1);
      }, 5000);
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
      await btn.requestPointerLock(); // unadjusted not supported: OS acceleration may skew the result
      notify("Raw input is not available in this browser, so pointer acceleration can skew the result. Turn it off for an accurate reading.");
    }
  });
  document.addEventListener("pointerlockchange", () => {
    measuring = document.pointerLockElement === btn;
    btn.textContent = measuring ? "Click to stop" : "Start";
    if (!measuring && counts) {
      const inches = Number($("dpi-distance").value) / 2.54;
      $("dpi-result").textContent = Math.round(Math.abs(counts) / inches).toLocaleString();
    }
  });
  document.addEventListener("mousemove", (e) => {
    if (!measuring) return;
    counts += e.movementX;
    $("dpi-counts").textContent = `${Math.abs(counts).toLocaleString()} counts`;
  });
  btn.addEventListener("mousedown", () => { if (measuring) document.exitPointerLock(); });
}

// ---------- sketch ----------

{
  const c = $("sketch");
  const ctx = c.getContext("2d");
  let last = null;
  c.addEventListener("contextmenu", (e) => { e.preventDefault(); ctx.clearRect(0, 0, c.width, c.height); });
  c.addEventListener("pointerdown", (e) => { if (e.button === 0) { c.setPointerCapture(e.pointerId); last = at(e); } });
  c.addEventListener("pointerup", () => { last = null; });
  c.addEventListener("pointermove", (e) => {
    if (!last) return;
    for (const ev of e.getCoalescedEvents ? e.getCoalescedEvents() : [e]) {
      const p = at(ev);
      ctx.strokeStyle = party ? `hsl(${performance.now() / 4 % 360} 90% 50%)` : "#18202c";
      ctx.lineWidth = 2 * devicePixelRatio;
      ctx.beginPath(); ctx.moveTo(last.x, last.y); ctx.lineTo(p.x, p.y); ctx.stroke();
      ctx.fillStyle = "#2b47f0";
      ctx.fillRect(p.x - 1, p.y - 1, 2, 2); // one dot per report shows sample spacing
      last = p;
    }
  });
  function at(e) {
    const r = c.getBoundingClientRect();
    return { x: (e.clientX - r.left) * devicePixelRatio, y: (e.clientY - r.top) * devicePixelRatio };
  }
}

// ---------- backup ----------

$("backup").addEventListener("click", async () => {
  try {
    const data = await api("/api/backup");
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
  if (!file) return;
  try {
    const backup = JSON.parse(await file.text());
    if (!confirm(`Restore settings for ${backup.model} saved ${backup.created}?`)) return;
    saved = await api("/api/restore", { method: "POST", body: backup });
    draft = clone(saved);
    render();
    notify("Backup restored and verified.");
  } catch (err) { notify(err.message, true); }
});

// ---------- hidden things ----------

let party = false;
{
  // Konami code: party mode. Visual only, nothing is sent to the mouse.
  const code = ["ArrowUp", "ArrowUp", "ArrowDown", "ArrowDown", "ArrowLeft", "ArrowRight", "ArrowLeft", "ArrowRight", "b", "a"];
  let i = 0;
  addEventListener("keydown", (e) => {
    i = e.key === code[i] ? i + 1 : (e.key === code[0] ? 1 : 0);
    if (i === code.length) {
      i = 0;
      party = !party;
      document.body.classList.toggle("party", party);
      notify(party ? "Party mode on. Only the screen changed, the mouse did not." : "Party mode off.");
    }
  });
}

// Triple-click the logo: packet log.
$("logo").addEventListener("click", async (e) => {
  if (e.detail !== 3) return;
  try {
    const log = await api("/api/log");
    $("log").textContent = log.map((l) => `${new Date(l.t * 1000).toLocaleTimeString()}  ${l.dir === "out" ? ">" : "<"}  ${l.hex}`).join("\n") || "No packets yet.";
    $("log-dialog").showModal();
  } catch (err) { notify(err.message, true); }
});

refresh();
setInterval(refresh, 4000);
