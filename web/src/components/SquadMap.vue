<script setup>
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from "vue";
import CityLook from "./CityLook.vue";

const MAP_MIN_ZOOM = 1;
const MAP_MAX_ZOOM = 8;
const MAP_WHEEL_LINE = 0.06;
const MAP_WHEEL_PIXEL = 0.0016;
const MAP_TAP_SLOP = 24;
const MAP_CITY_SLOP = 64;
const MAP_POP_HALF_W = 160;
const MAP_POP_HALF_H = 52;
const MAP_REFRESH_MS = 2000;
const OPEN_RETRY_MS = 1000;
const OPEN_RETRY_MAX = 12;
const LEAD_BUSY = "指挥者正在调动";
const MAP_HIT_MIN = 28;
const MAP_CITY_R = 5.5;
const MAP_CAPITAL_R = 9;
const MAP_HIT_PAD = 18;
const MAP_NAME_CHAR_W = 8;
const MAP_NAME_TOP = 24;
const MAP_NAME_BOT = 12;
const MAP_NAME_MID = 6;
const CAPITAL_ID = 9101;
const SUPPLY_HOME_SCALE = 1000;
const SUPPLY_CAPITAL_OFFSET = 101;
const SUPPLY_CAP_MIN = 101;
const NEED_START = "先开始编队任务";
const TASK_PAUSE = "编队任务暂停着，先继续";

const FLAG = {
  1: "#009246",
  2: "#E39A12",
  3: "#6C3082",
  4: "#DD0000",
  5: "#8B5A2B",
  6: "#0055A4",
  21: "#2C2620",
};

const props = defineProps({
  lead: { type: Boolean, default: false },
  showErr: { type: Function, default: null },
});

const view = ref({ cities: [], width: 320, height: 180, team: null, countries: [], lead: false });
const cityId = ref(0);
const actOn = ref(false);
const lookOn = ref(false);
const pickOp = ref("");
const asked = ref(0);
const actAt = ref(null);
const mapDrag = ref(false);
const mapSvg = ref(null);
const busy = ref(false);
const lines = ref([]);
const hint = ref("");
let zoom = 1;
let camX = 0;
let camY = 0;
let camSet = false;
let camFrame = 0;
let wheelDY = 0;
let wheelMode = 0;
let wheelX = 0;
let wheelY = 0;
let panDX = 0;
let panDY = 0;
let pinch = null;
let pinchWant = null;
let pointing = false;
let mapBox = null;
let dragMoved = false;
let dragAt = null;
let pressAt = null;
let pressCity = null;
let mapTimer = 0;
let mapRaw = "";
const fingers = new Map();

const city = computed(() => (view.value.cities || []).find((c) => c.id === cityId.value) || null);
const actStyle = computed(() => actAt.value
  ? { left: actAt.value.x + "px", top: actAt.value.y + "px" }
  : null);
const seated = computed(() => {
  const by = {};
  for (const m of (view.value.team && view.value.team.roster) || []) {
    if (m.state !== "in") continue;
    const id = m.here_id || 0;
    if (!id) continue;
    if (!by[id]) by[id] = [];
    by[id].push(m.username || "成员");
  }
  return by;
});
const edges = computed(() => {
  const by = {};
  for (const c of view.value.cities || []) by[c.id] = c;
  const out = [];
  for (const c of view.value.cities || []) {
    for (const n of c.near || []) {
      if (n > c.id && by[n]) out.push({ id: c.id + "-" + n, x1: c.x, y1: c.y, x2: by[n].x, y2: by[n].y });
    }
  }
  return out;
});
const commanding = computed(() => !!(props.lead || view.value.lead));
const lookMembers = computed(() => (view.value.team && view.value.team.roster) || []);
const countryId = computed(() => Number((view.value.team && view.value.team.country_id) || 0));
const supplyCap = computed(() => countryId.value * SUPPLY_HOME_SCALE + SUPPLY_CAPITAL_OFFSET);

function canSupply(c) {
  const cap = supplyCap.value;
  return !!(c && cap > SUPPLY_CAP_MIN && (c.id === cap || (c.near || []).includes(cap)));
}

function fill(id) {
  return FLAG[Math.abs(Number(id) || 0)] || "#A89880";
}

function ringR(c, kind) {
  const base = c.capital || c.id === CAPITAL_ID ? MAP_CAPITAL_R : MAP_CITY_R;
  if (kind === "seat") return base + 6;
  return base + (seated.value[c.id] ? 12 : 6);
}

function mapSize() {
  return { w: Number(view.value.width) || 1, h: Number(view.value.height) || 1 };
}

function frameBox() {
  const { w, h } = mapSize();
  const vw = w / zoom;
  const vh = h / zoom;
  return `${camX - vw / 2} ${camY - vh / 2} ${vw} ${vh}`;
}

function paintCam() {
  const svg = mapSvg.value;
  if (svg) svg.setAttribute("viewBox", frameBox());
}

function placeCam() {
  const w = Number(view.value.width) || 0;
  const h = Number(view.value.height) || 0;
  if (!w || !h || camSet) return;
  camX = w / 2;
  camY = h / 2;
  camSet = true;
  paintCam();
}

function clampCam() {
  const { w, h } = mapSize();
  const vw = w / zoom;
  const vh = h / zoom;
  camX = vw >= w ? w / 2 : Math.min(w - vw / 2, Math.max(vw / 2, camX));
  camY = vh >= h ? h / 2 : Math.min(h - vh / 2, Math.max(vh / 2, camY));
}

async function loadMap() {
  const r = await fetch("/api/desk/map", { credentials: "same-origin" });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(data.error || "请求失败");
  const raw = JSON.stringify(data);
  if (raw !== mapRaw) {
    mapRaw = raw;
    view.value = data;
    await nextTick();
    placeCam();
    paintCam();
  } else if (!camSet) {
    await nextTick();
    placeCam();
  }
}

function unitScale(svg) {
  const m = svg && svg.getScreenCTM && svg.getScreenCTM();
  if (!m || !m.a || !m.d) return { x: 1, y: 1 };
  return { x: 1 / m.a, y: 1 / m.d };
}

function scheduleCam() {
  if (camFrame) return;
  camFrame = requestAnimationFrame(flushCam);
}

function zoomAt(svg, next, clientX, clientY) {
  if (!svg.getScreenCTM() || next === zoom) return;
  const pt = svg.createSVGPoint();
  pt.x = clientX;
  pt.y = clientY;
  const here = pt.matrixTransform(svg.getScreenCTM().inverse());
  const { w, h } = mapSize();
  const vw = w / zoom;
  const vh = h / zoom;
  const fx = (here.x - (camX - vw / 2)) / vw;
  const fy = (here.y - (camY - vh / 2)) / vh;
  const nw = w / next;
  const nh = h / next;
  camX = here.x - fx * nw + nw / 2;
  camY = here.y - fy * nh + nh / 2;
  zoom = next;
  clampCam();
  paintCam();
}

function flushCam() {
  camFrame = 0;
  const svg = mapSvg.value;
  if (!svg) {
    wheelDY = 0;
    panDX = 0;
    panDY = 0;
    pinchWant = null;
    return;
  }
  if (panDX || panDY) {
    const u = unitScale(svg);
    camX -= panDX * u.x;
    camY -= panDY * u.y;
    panDX = 0;
    panDY = 0;
    clampCam();
    paintCam();
  }
  if (pinchWant != null) {
    const next = pinchWant;
    pinchWant = null;
    zoomAt(svg, next, wheelX, wheelY);
  }
  if (!wheelDY || !svg.getScreenCTM()) {
    wheelDY = 0;
    return;
  }
  const step = wheelMode === 1 ? MAP_WHEEL_LINE : MAP_WHEEL_PIXEL;
  const next = Math.min(MAP_MAX_ZOOM, Math.max(MAP_MIN_ZOOM, zoom * Math.exp(-wheelDY * step)));
  wheelDY = 0;
  zoomAt(svg, next, wheelX, wheelY);
}

function onMapWheel(e) {
  wheelDY += e.deltaY;
  wheelMode = e.deltaMode;
  wheelX = e.clientX;
  wheelY = e.clientY;
  scheduleCam();
}

function fingerSpan() {
  const pts = [...fingers.values()];
  if (pts.length < 2) return null;
  const dist = Math.hypot(pts[0].x - pts[1].x, pts[0].y - pts[1].y) || 1;
  return { dist, x: (pts[0].x + pts[1].x) / 2, y: (pts[0].y + pts[1].y) / 2 };
}

function holdPointers() {
  if (!mapBox || !mapBox.setPointerCapture) return;
  for (const id of fingers.keys()) {
    try { mapBox.setPointerCapture(id); } catch (err) { /* 手指已经松开 */ }
  }
}

function screenOf(m, x, y) {
  return { x: m.a * x + m.c * y + m.e, y: m.b * x + m.d * y + m.f };
}

function cityAt(clientX, clientY) {
  const svg = mapSvg.value;
  const m = svg && svg.getScreenCTM && svg.getScreenCTM();
  if (!m) return null;
  const scale = Math.hypot(m.a, m.b) || 1;
  let dotHit = null;
  let dotD = Infinity;
  let nameHit = null;
  let nameD = Infinity;
  for (const c of view.value.cities || []) {
    const dot = screenOf(m, c.x, c.y);
    const dx = clientX - dot.x;
    const dy = clientY - dot.y;
    const r = Math.max(MAP_HIT_MIN, ((c.capital || c.id === CAPITAL_ID) ? MAP_CAPITAL_R : MAP_CITY_R) * scale + MAP_HIT_PAD);
    const dd = dx * dx + dy * dy;
    if (dd <= r * r && dd < dotD) {
      dotD = dd;
      dotHit = c;
    }
    const lab = screenOf(m, c.lx ?? c.x, c.ly ?? c.y);
    const half = Math.max(MAP_HIT_MIN, String(c.name || "").length * MAP_NAME_CHAR_W);
    if (Math.abs(clientX - lab.x) <= half && clientY >= lab.y - MAP_NAME_TOP && clientY <= lab.y + MAP_NAME_BOT) {
      const nd = (clientX - lab.x) ** 2 + (clientY - (lab.y - MAP_NAME_MID)) ** 2;
      if (nd < nameD) {
        nameD = nd;
        nameHit = c;
      }
    }
  }
  return dotHit || nameHit;
}

function cityUnder(x, y) {
  const el = document.elementFromPoint(x, y);
  const node = el && el.closest ? el.closest("[data-city]") : null;
  if (node) {
    const id = Number(node.getAttribute("data-city"));
    const found = (view.value.cities || []).find((c) => c.id === id);
    if (found) return found;
  }
  return cityAt(x, y);
}

function onMapDown(e) {
  if (e.pointerType === "mouse" && e.button !== 0) return;
  if (e.pointerType !== "mouse" && e.cancelable) e.preventDefault();
  fingers.set(e.pointerId, { x: e.clientX, y: e.clientY });
  mapBox = e.currentTarget;
  const span = fingerSpan();
  if (span) {
    pinch = { dist: span.dist, zoom, x: span.x, y: span.y };
    dragAt = null;
    pressAt = null;
    pressCity = null;
    dragMoved = true;
    mapDrag.value = true;
    holdPointers();
  } else {
    dragMoved = false;
    dragAt = { x: e.clientX, y: e.clientY };
    pressAt = { x: e.clientX, y: e.clientY };
    pressCity = cityUnder(e.clientX, e.clientY);
  }
  if (pointing) return;
  pointing = true;
  window.addEventListener("pointermove", onMapMove);
  window.addEventListener("pointerup", onMapUp);
  window.addEventListener("pointercancel", onMapUp);
}

function onMapMove(e) {
  if (!fingers.has(e.pointerId)) return;
  if (fingers.size >= 2) e.preventDefault();
  fingers.set(e.pointerId, { x: e.clientX, y: e.clientY });
  const span = fingerSpan();
  if (span) {
    if (!pinch) pinch = { dist: span.dist, zoom, x: span.x, y: span.y };
    panDX += span.x - pinch.x;
    panDY += span.y - pinch.y;
    pinch.x = span.x;
    pinch.y = span.y;
    wheelX = span.x;
    wheelY = span.y;
    pinchWant = Math.min(MAP_MAX_ZOOM, Math.max(MAP_MIN_ZOOM, pinch.zoom * (span.dist / pinch.dist)));
    if (!dragMoved) holdPointers();
    dragMoved = true;
    mapDrag.value = true;
    scheduleCam();
    return;
  }
  if (!dragAt) return;
  const dx = e.clientX - dragAt.x;
  const dy = e.clientY - dragAt.y;
  const slop = pressCity ? MAP_CITY_SLOP : MAP_TAP_SLOP;
  if (!dragMoved) {
    if (dx * dx + dy * dy <= slop * slop) return;
    dragMoved = true;
    mapDrag.value = true;
    holdPointers();
    if (e.cancelable) e.preventDefault();
    dragAt = { x: e.clientX, y: e.clientY };
    return;
  }
  panDX += dx;
  panDY += dy;
  dragAt = { x: e.clientX, y: e.clientY };
  scheduleCam();
}

function onMapUp(e) {
  if (e && e.pointerId != null) fingers.delete(e.pointerId);
  else fingers.clear();
  if (fingers.size >= 2) return;
  pinch = null;
  if (fingers.size === 1) {
    const p = [...fingers.values()][0];
    dragAt = { x: p.x, y: p.y };
    dragMoved = true;
    return;
  }
  const start = pressAt;
  const aimed = pressCity;
  const x = e && e.clientX;
  const y = e && e.clientY;
  const hasUp = !!(e && (x || y));
  const slop = aimed ? MAP_CITY_SLOP : MAP_TAP_SLOP;
  const tap = !!(e && e.type === "pointerup" && start && !dragMoved
    && (!hasUp || Math.hypot(x - start.x, y - start.y) <= slop));
  pressAt = null;
  pressCity = null;
  dragAt = null;
  mapDrag.value = false;
  if (!pointing) return;
  pointing = false;
  window.removeEventListener("pointermove", onMapMove);
  window.removeEventListener("pointerup", onMapUp);
  window.removeEventListener("pointercancel", onMapUp);
  if (!tap) return;
  const found = aimed || (hasUp && cityUnder(x, y)) || cityUnder(start.x, start.y);
  if (found) pick(found, e);
}

function placeAct(ev) {
  const map = mapSvg.value && mapSvg.value.parentElement;
  if (!map || !ev || typeof ev.clientX !== "number") {
    actAt.value = null;
    return;
  }
  const box = map.getBoundingClientRect();
  actAt.value = {
    x: Math.min(box.width - 8 - MAP_POP_HALF_W, Math.max(8 + MAP_POP_HALF_W, ev.clientX - box.left)),
    y: Math.min(box.height - 8 - MAP_POP_HALF_H, Math.max(8 + MAP_POP_HALF_H, ev.clientY - box.top)),
  };
}

function pick(c, ev) {
  cityId.value = c.id;
  actOn.value = true;
  lookOn.value = false;
  pickOp.value = "";
  placeAct(ev);
}

function askPick(op) {
  if (!city.value || busy.value || !commanding.value) return;
  if (op === "attack" && blockAttackIfIdle()) return;
  pickOp.value = op;
  lookOn.value = false;
  actOn.value = false;
}

async function postAct(body) {
  const path = commanding.value ? "/api/desk/command" : "/api/desk/self";
  const r = await fetch(path, {
    method: "POST",
    credentials: "same-origin",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(data.error || "请求失败");
  return data;
}

function taskState() {
  return (view.value.team && view.value.team.task) || "";
}

function showActErr(message) {
  const text = String(message || "");
  if (text.includes(NEED_START)) {
    hint.value = NEED_START;
    return;
  }
  if (props.showErr) props.showErr(text);
}

function blockAttackIfIdle() {
  const task = taskState();
  if (task === "pause") {
    if (props.showErr) props.showErr(TASK_PAUSE);
    return true;
  }
  if (task !== "run") {
    hint.value = NEED_START;
    return true;
  }
  return false;
}

async function act(op) {
  if (!city.value || busy.value) return;
  if (op === "open") {
    await sendOpen(0);
    return;
  }
  if (op === "attack" && blockAttackIfIdle()) return;
  busy.value = true;
  try {
    if (!commanding.value && op !== "move" && op !== "attack") {
      throw new Error("只能移动、打开或单人攻击");
    }
    const data = await postAct({ op, city_id: city.value.id });
    lines.value = data.lines || [];
    actOn.value = false;
    await loadMap();
  } catch (e) {
    showActErr(e.message);
  } finally {
    busy.value = false;
  }
}

async function sendOpen(page) {
  if (!city.value || busy.value) return;
  const task = taskState();
  if (task === "pause") {
    if (props.showErr) props.showErr(TASK_PAUSE);
    return;
  }
  busy.value = true;
  try {
    lookOn.value = true;
    asked.value = city.value.id;
    actOn.value = false;
    const body = { op: "open", city_id: city.value.id };
    if (commanding.value && view.value.self) body.user_ids = [view.value.self];
    if (page > 0) body.page = page;
    let data = null;
    for (let i = 0; i < OPEN_RETRY_MAX; i++) {
      try {
        data = await postAct(body);
        break;
      } catch (e) {
        const busyLead = String(e.message || "").includes(LEAD_BUSY);
        if (!busyLead || i === OPEN_RETRY_MAX - 1 || !lookOn.value) throw e;
        await loadMap().catch(() => {});
        await new Promise((resolve) => setTimeout(resolve, OPEN_RETRY_MS));
        if (!lookOn.value) return;
      }
    }
    lines.value = (data && data.lines) || [];
    await loadMap();
  } catch (e) {
    if (props.showErr) props.showErr(e.message);
    await loadMap().catch(() => {});
  } finally {
    busy.value = false;
  }
}

async function supplyMorale() {
  if (!city.value || busy.value) return;
  if (!commanding.value) {
    if (props.showErr) props.showErr("队员不能补士气");
    return;
  }
  if (!canSupply(city.value)) return;
  const task = taskState();
  if (task === "pause") {
    if (props.showErr) props.showErr(TASK_PAUSE);
    return;
  }
  if (task !== "run") {
    if (props.showErr) props.showErr(NEED_START);
    return;
  }
  if (!window.confirm("用体力补士气？人要在本国首都或相邻城，体力要大于 70。")) return;
  busy.value = true;
  try {
    const data = await postAct({ op: "morale", city_id: 0 });
    lines.value = data.lines || [];
    actOn.value = false;
    await loadMap();
  } catch (e) {
    if (props.showErr) props.showErr(e.message);
  } finally {
    busy.value = false;
  }
}

async function startTask() {
  const r = await fetch("/api/desk/task", {
    method: "POST",
    credentials: "same-origin",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ state: "run" }),
  });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(data.error || "请求失败");
}

async function clearCity() {
  if (!city.value || busy.value) return;
  if (!commanding.value) {
    if (props.showErr) props.showErr("队员不能清城");
    return;
  }
  const task = (view.value.team && view.value.team.task) || "";
  const lead = task === "run" ? "" : (task === "pause" ? "指挥编队暂停着。继续并" : "指挥编队还没开启。开启并");
  if (!window.confirm(`${lead}清城 ${city.value.name}？队里已加入的号都会排。留空 UID，打整座城。优先攻打按各号自己的扫页，恢复卡也按各号自己的上限。`)) return;
  busy.value = true;
  try {
    if (task !== "run") await startTask();
    const data = await postAct({ op: "clear", city_id: city.value.id });
    lines.value = data.lines || [];
    await loadMap();
  } catch (e) {
    if (props.showErr) props.showErr(e.message);
  } finally {
    busy.value = false;
  }
}

async function sendPick(whoId) {
  if (!city.value || busy.value || !pickOp.value || !whoId) return;
  if (!commanding.value) {
    if (props.showErr) props.showErr("队员不能指定别人");
    return;
  }
  const op = pickOp.value;
  if (op === "attack" && blockAttackIfIdle()) return;
  const row = lookMembers.value.find((m) => m.id === whoId);
  const name = (row && row.username) || "这名队员";
  const how = op === "move" ? `让 ${name} 移动到` : `让 ${name} 攻打`;
  const extra = op === "attack" ? "敌城有人就打，空城会占领。" : "";
  if (!window.confirm(`${how} ${city.value.name}？${extra}`)) return;
  busy.value = true;
  try {
    const data = await postAct({ op, city_id: city.value.id, user_ids: [whoId] });
    lines.value = data.lines || [];
    pickOp.value = "";
    await loadMap();
  } catch (e) {
    showActErr(e.message);
  } finally {
    busy.value = false;
  }
}

async function hitPerson(p, together, whoId) {
  if (!city.value || busy.value || !p || !p.uid) return;
  if (!commanding.value && together) {
    if (props.showErr) props.showErr("队员不能一起进攻");
    return;
  }
  if (together && blockAttackIfIdle()) return;
  if (commanding.value && !together && !whoId) {
    if (props.showErr) props.showErr("先选要调动的人");
    return;
  }
  const who = p.name || p.uid;
  let again = false;
  if (!commanding.value && !together) {
    try {
      const r = await fetch("/api/atk-fail", { credentials: "same-origin" });
      const data = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(data.error || "请求失败");
      const failed = (data.items || []).some((it) => String(it.uid) === String(p.uid));
      if (failed) {
        if (!window.confirm(`对方 ${who} 在战败库，是否继续进攻？`)) return;
        again = true;
      } else if (!window.confirm(`用当前登录的这个号自己打 ${who}？`)) {
        return;
      }
    } catch (e) {
      if (props.showErr) props.showErr(e.message);
      return;
    }
  } else {
    let how = together ? "编队里还在的人一起进攻" : "用当前登录的这个号自己打";
    if (commanding.value && !together) {
      const row = lookMembers.value.find((m) => m.id === whoId);
      how = `让 ${(row && row.username) || "这名队员"} 单人进攻`;
    }
    if (!window.confirm(`${how} ${who}？`)) return;
  }
  busy.value = true;
  try {
    const body = {
      op: "attack",
      city_id: city.value.id,
      uid: String(p.uid),
      solo: !together,
    };
    if (commanding.value && !together) body.user_ids = [whoId];
    if (!commanding.value && !together) body.again = again;
    const data = await postAct(body);
    lines.value = data.lines || [];
    await loadMap();
  } catch (e) {
    showActErr(e.message);
  } finally {
    busy.value = false;
  }
}

watch(() => props.lead, () => { actOn.value = false; lookOn.value = false; pickOp.value = ""; });
watch(cityId, (id) => {
  if (lookOn.value && id !== asked.value) lookOn.value = false;
  pickOp.value = "";
});

onMounted(() => {
  loadMap().catch((e) => { if (props.showErr) props.showErr(e.message); });
  mapTimer = setInterval(() => { loadMap().catch(() => {}); }, MAP_REFRESH_MS);
});
onUnmounted(() => {
  clearInterval(mapTimer);
  onMapUp();
  if (camFrame) cancelAnimationFrame(camFrame);
});
</script>

<template>
  <div class="desk squad-map">
    <div
      class="desk-map"
      :class="{ 'is-drag': mapDrag }"
      @wheel.prevent="onMapWheel"
      @pointerdown="onMapDown">
      <svg v-if="view.cities.length" ref="mapSvg" role="img" aria-label="城市地图">
        <line v-for="e in edges" :key="e.id" :x1="e.x1" :y1="e.y1" :x2="e.x2" :y2="e.y2" />
        <g v-for="c in view.cities" :key="c.id" :data-city="c.id">
          <circle
            v-if="seated[c.id]"
            class="desk-ring desk-ring-seat"
            :cx="c.x" :cy="c.y" :r="ringR(c, 'seat')">
            <title>{{ seated[c.id].join("、") }}</title>
          </circle>
          <circle
            v-if="c.id === cityId"
            class="desk-ring desk-ring-pick"
            :cx="c.x" :cy="c.y" :r="ringR(c, 'pick')" />
          <circle
            :cx="c.x" :cy="c.y" :r="c.capital || c.id === CAPITAL_ID ? MAP_CAPITAL_R : MAP_CITY_R"
            :fill="fill(c.owner)"
            :stroke="c.id === cityId ? '#1a1a1a' : '#fff'"
            :stroke-width="c.id === cityId ? 2.4 : 1">
            <title>{{ c.name }} {{ c.id }}<template v-if="seated[c.id]"> · {{ seated[c.id].join("、") }}</template></title>
          </circle>
          <text :x="c.lx || c.x + 8" :y="c.ly || c.y + 3" text-anchor="middle">{{ c.name }}</text>
        </g>
      </svg>
      <p v-else class="muted">城市目录还没装上。</p>
      <div
        v-if="actOn && city && !lookOn && !pickOp"
        class="desk-act"
        :style="actStyle"
        role="dialog"
        :aria-label="city.name + ' 的操作'"
        @pointerdown.stop
        @wheel.stop>
        <div class="desk-pop-head">
          <h3>{{ city.name }} {{ city.id }}</h3>
          <button type="button" class="ghost" @click="actOn = false">关闭</button>
        </div>
        <p v-if="commanding && canSupply(city)" class="muted">这里可以用体力补士气</p>
        <div class="desk-tools" role="group" aria-label="操作">
          <button type="button" :disabled="busy" @click="act('move')">移动</button>
          <button v-if="commanding" type="button" :disabled="busy" @click="askPick('move')">单人移动</button>
          <button v-if="commanding" type="button" :disabled="busy" @click="act('attack')">攻打</button>
          <button v-if="commanding" type="button" :disabled="busy" @click="askPick('attack')">单人攻打</button>
          <button v-else type="button" :disabled="busy" @click="act('attack')">单人攻击</button>
          <button type="button" :disabled="busy" @click="act('open')">打开</button>
          <button v-if="commanding && canSupply(city)" type="button" class="ghost" :disabled="busy" @click="supplyMorale">补士气</button>
        </div>
      </div>
      <CityLook
        v-if="pickOp && city && commanding"
        :city="city"
        :members="lookMembers"
        :country-id="countryId"
        :busy="busy"
        :assign="true"
        :pick-op="pickOp"
        :self-id="Number(view.self) || 0"
        @close="pickOp = ''"
        @pick="sendPick"
      />
      <CityLook
        v-else-if="lookOn && city"
        :city="city"
        :members="lookMembers"
        :country-id="countryId"
        :asked="asked"
        :busy="busy"
        :together="commanding"
        :assign="commanding"
        :clear="commanding"
        :self-id="Number(view.self) || 0"
        @close="lookOn = false"
        @page="sendOpen"
        @hit="hitPerson"
        @clear="clearCity"
      />
    </div>
    <ul v-if="lines.length" class="desk-lines">
      <li v-for="(line, i) in lines" :key="i">{{ line }}</li>
    </ul>
    <div v-if="hint" class="modal" @click.self="hint = ''">
      <div class="modal-card bad" role="dialog" aria-modal="true" aria-labelledby="squad-start-title">
        <h2 id="squad-start-title">{{ hint }}</h2>
        <p>编队任务还没开始。先点开始，再攻打。</p>
        <button type="button" @click="hint = ''">知道了</button>
      </div>
    </div>
  </div>
</template>
