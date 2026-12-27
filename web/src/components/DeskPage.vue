<script setup>
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from "vue";
import SquadPanel from "./SquadPanel.vue";

const view = ref({ cities: [], accounts: [], teams: [], countries: [], width: 320, height: 180 });
const err = ref("");
const lines = ref([]);
const busy = ref(false);
const hits = ref([]);
const hitTotal = ref(0);
const hitPage = ref(1);
const hitPages = ref(1);
const hitWho = ref("");
const hitResult = ref("");
const hitQ = ref("");
const teamId = ref(0);
const supplyDraft = ref({});
const supplyBusy = ref(0);
const actOn = ref(false);
const actAt = ref(null);
const asked = ref(0);
const cityId = ref(0);
const called = ref([]);
const lookOn = ref(false);
const lookCity = ref(0);
const lookPage = ref(0);
const organizerId = ref("");
const countryId = ref("");
const newName = ref("国战编队");
const mapDrag = ref(false);
const mapSvg = ref(null);
let timer = 0;
let seatTimer = 0;
let seatBusy = false;
let dragMoved = false;
let dragAt = null;
let pressAt = null;
let pressCity = null;
let shieldClick = false;
let camSet = false;
let deskRaw = "";
let zoom = 1;
let camX = 0;
let camY = 0;
let camFrame = 0;
let wheelDY = 0;
let wheelMode = 0;
let wheelX = 0;
let wheelY = 0;
let panDX = 0;
let panDY = 0;
let pinchWant = null;
let pinch = null;
let pointing = false;
let mapBox = null;
const fingers = new Map();

const FLAG = {
  1: "#009246", // 意大利，旗面的绿
  2: "#E39A12", // 美国，橙黄
  3: "#6C3082", // 英国，紫
  4: "#DD0000", // 德国，旗面的红
  5: "#8B5A2B", // 苏联，棕
  6: "#0055A4", // 法国，旗面的蓝
  21: "#2C2620", // 黑暗联盟
};

async function api(path, body) {
  const r = await fetch(path, {
    method: body ? "POST" : "GET",
    credentials: "same-origin",
    headers: body ? { "Content-Type": "application/json" } : {},
    body: body ? JSON.stringify(body) : undefined,
  });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(data.error || "请求失败");
  return data;
}

function mapSize() {
  return {
    w: Number(view.value.width) || 1,
    h: Number(view.value.height) || 1,
  };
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

async function load() {
  const data = await api("/api/admin/desk");
  const raw = JSON.stringify(data);
  if (raw !== deskRaw) {
    deskRaw = raw;
    view.value = data;
    await nextTick();
    placeCam();
  } else if (!camSet) {
    await nextTick();
    placeCam();
  }
  if (!view.value.teams.some((t) => t.id === teamId.value)) teamId.value = view.value.teams[0]?.id || 0;
}

function clampCam() {
  const { w, h } = mapSize();
  const vw = w / zoom;
  const vh = h / zoom;
  camX = vw >= w ? w / 2 : Math.min(w - vw / 2, Math.max(vw / 2, camX));
  camY = vh >= h ? h / 2 : Math.min(h - vh / 2, Math.max(vh / 2, camY));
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
  const step = wheelMode === 1 ? 0.06 : 0.0016;
  const next = Math.min(8, Math.max(1, zoom * Math.exp(-wheelDY * step)));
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
    const r = Math.max(28, ((c.capital || c.id === 9101) ? 9 : 5.5) * scale + 18);
    const dd = dx * dx + dy * dy;
    if (dd <= r * r && dd < dotD) {
      dotD = dd;
      dotHit = c;
    }
    const lab = screenOf(m, c.lx ?? c.x, c.ly ?? c.y);
    const half = Math.max(28, String(c.name || "").length * 8);
    if (Math.abs(clientX - lab.x) <= half && clientY >= lab.y - 24 && clientY <= lab.y + 12) {
      const nd = (clientX - lab.x) ** 2 + (clientY - (lab.y - 6)) ** 2;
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
    pinchWant = Math.min(8, Math.max(1, pinch.zoom * (span.dist / pinch.dist)));
    if (!dragMoved) holdPointers();
    dragMoved = true;
    mapDrag.value = true;
    scheduleCam();
    return;
  }
  if (!dragAt) return;
  const dx = e.clientX - dragAt.x;
  const dy = e.clientY - dragAt.y;
  const slop = pressCity ? 64 : 24;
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
  const slop = aimed ? 64 : 24;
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

const team = computed(() => view.value.teams.find((t) => t.id === teamId.value) || null);
const accounts = computed(() => view.value.accounts || []);
const byId = computed(() => {
  const map = {};
  for (const a of accounts.value) map[a.id] = a;
  return map;
});
const city = computed(() => (view.value.cities || []).find((c) => c.id === cityId.value) || null);
const actStyle = computed(() => actAt.value
  ? { left: actAt.value.x + "px", top: actAt.value.y + "px" }
  : null);
const organizer = computed(() => byId.value[Number(organizerId.value)] || null);

watch(organizer, (who) => {
  if (who && who.country) countryId.value = String(who.country);
});
watch([teamId, hitWho, hitResult, hitQ], () => {
  hitPage.value = 1;
});
watch(cityId, (id) => {
  if (lookOn.value && id !== lookCity.value) lookOn.value = false;
});

const squad = computed(() => {
  const current = team.value;
  if (!current) return null;
  const who = byId.value[current.organizer_id];
  return {
    team_id: current.id,
    name: current.name || "国战编队",
    region: current.region,
    country_name: current.country_name || "",
    organizer: who && who.username ? who.username : "指挥者",
    self: false,
    state: "in",
    task: current.task || "idle",
    task_text: current.task_text || "未开始",
    roster: current.roster || [],
  };
});

const members = computed(() => {
  if (!team.value) return [];
  const ids = (team.value.roster || []).filter((m) => m.state === "in").map((m) => m.id);
  return ids.map((id) => byId.value[id]).filter(Boolean);
});

watch(members, (rows) => {
  const ids = new Set(rows.map((a) => a.id));
  const next = called.value.filter((id) => ids.has(id));
  if (next.length !== called.value.length) called.value = next;
  const drafts = {};
  let changed = false;
  for (const id of Object.keys(supplyDraft.value)) {
    if (!ids.has(Number(id))) {
      changed = true;
      continue;
    }
    drafts[id] = supplyDraft.value[id];
  }
  for (const a of rows) {
    if (drafts[a.id]) continue;
    drafts[a.id] = {
      cards: String(a.card_max ?? 100),
      away: String(a.away_morale ?? 100),
    };
    changed = true;
  }
  if (changed) supplyDraft.value = drafts;
});

const supplyCap = computed(() => (team.value ? team.value.country_id * 1000 + 101 : 0));
const edges = computed(() => {
  const by = {};
  for (const c of view.value.cities || []) by[c.id] = c;
  const lines = [];
  for (const c of view.value.cities || []) {
    for (const n of c.near || []) {
      if (n > c.id && by[n]) lines.push({ id: c.id + "-" + n, x1: c.x, y1: c.y, x2: by[n].x, y2: by[n].y });
    }
  }
  return lines;
});

function canSupply(c) {
  const cap = supplyCap.value;
  return cap > 101 && (c.id === cap || (c.near || []).includes(cap));
}

function fill(id) {
  return FLAG[Math.abs(Number(id) || 0)] || "#A89880";
}

const seated = computed(() => {
  const by = {};
  for (const a of members.value) {
    const id = a.here_id || 0;
    if (!id) continue;
    if (!by[id]) by[id] = [];
    by[id].push(a.username || "成员");
  }
  return by;
});

function ringR(c, kind) {
  const base = c.capital || c.id === 9101 ? 9 : 5.5;
  if (kind === "seat") return base + 6;
  return base + (seated.value[c.id] ? 12 : 6);
}

const looks = computed(() => {
  const rows = [];
  for (const a of members.value) {
    const look = a.look || {};
    if (look.city) rows.push({ who: a, look });
  }
  return rows;
});

const shownLook = computed(() => {
  const rows = looks.value.filter((row) => row.look.city === cityId.value);
  return rows.find((row) => Number(row.look.page) === lookPage.value) || rows[0] || null;
});
const lookBag = computed(() => (shownLook.value && shownLook.value.look) || null);
const lookLocal = computed(() => {
  const look = lookBag.value;
  return !!(look && look.page == null && (look.players || []).length > 15);
});
const lookRows = computed(() => {
  const look = lookBag.value;
  if (!look || !lookOn.value) return [];
  const all = look.players || [];
  if (look.page == null) return all.slice(lookPage.value * 15, lookPage.value * 15 + 15);
  if (Number(look.page) !== lookPage.value) return [];
  return all.slice(0, 15);
});
const lookPages = computed(() => {
  const look = lookBag.value;
  if (!look) return 0;
  if (look.page == null) return Math.max(1, Math.ceil((look.players || []).length / 15));
  if (look.count == null) return 0;
  return Math.max(1, Math.ceil(Number(look.count) / 15));
});
const lookWaiting = computed(() => {
  if (!lookOn.value || !city.value) return false;
  const look = lookBag.value;
  if (!look) return asked.value === city.value.id;
  if (look.page == null) return false;
  return Number(look.page) !== lookPage.value;
});
const lookNext = computed(() => {
  const look = lookBag.value;
  if (!look || lookWaiting.value) return false;
  if (look.page == null) return (lookPage.value + 1) * 15 < (look.players || []).length;
  if (lookPages.value) return lookPage.value + 1 < lookPages.value;
  return !!look.full;
});
function sideOf(p) {
  const mine = team.value ? Number(team.value.country_id) || 0 : 0;
  const side = Number(p.country) || 0;
  if (!mine || !side) return "";
  return side === mine ? "己方" : "敌方";
}
const opening = computed(() => {
  const look = lookBag.value;
  if (!city.value || (look && !lookWaiting.value)) return "";
  const id = String(city.value.id);
  for (const a of members.value) {
    const note = a.desk_note || "";
    if (note.includes("打开") && note.includes(id)) return note;
  }
  return "";
});

async function loadHits() {
  if (!teamId.value) {
    hits.value = [];
    hitTotal.value = 0;
    hitPages.value = 1;
    return;
  }
  const q = new URLSearchParams({
    team_id: String(teamId.value),
    page: String(hitPage.value),
    who: hitWho.value.trim(),
    result: hitResult.value,
    q: hitQ.value.trim(),
  });
  const data = await api("/api/admin/desk/hits?" + q.toString());
  hits.value = data.items || [];
  hitTotal.value = data.total || 0;
  hitPage.value = data.page || 1;
  hitPages.value = data.pages || 1;
}

function applySeats(rows) {
  const team = (view.value.teams || []).find((t) => t.id === teamId.value);
  if (!team || !team.roster) return;
  const by = new Map(rows.map((r) => [r.id, r]));
  for (const m of team.roster) {
    const next = by.get(m.id);
    if (!next) continue;
    const here = next.here || "";
    const hereId = next.here_id || 0;
    if (m.here !== here) m.here = here;
    if (m.here_id !== hereId) m.here_id = hereId;
    if (m.cards !== next.cards) m.cards = next.cards;
  }
  for (const a of view.value.accounts || []) {
    const next = by.get(a.id);
    if (!next) continue;
    const here = next.here || "";
    const hereId = next.here_id || 0;
    if (a.here !== here) a.here = here;
    if (a.here_id !== hereId) a.here_id = hereId;
  }
}

async function loadSeats() {
  if (!teamId.value || seatBusy) return;
  seatBusy = true;
  try {
    const data = await api("/api/admin/desk/seats?team_id=" + teamId.value);
    applySeats(data.roster || []);
  } catch (e) {
    /* 城市刷新失败时留着上一次的位置 */
  } finally {
    seatBusy = false;
  }
}

async function refresh() {
  try {
    await load();
    await loadHits();
    err.value = "";
  } catch (e) {
    err.value = e.message;
  }
}

async function send(action, extra) {
  busy.value = true;
  err.value = "";
  try {
    const data = await api("/api/admin/desk", { action, ...extra });
    view.value = data;
    deskRaw = JSON.stringify(data);
    if (data.lines) lines.value = data.lines;
    await nextTick();
    paintCam();
  } catch (e) {
    err.value = e.message;
  } finally {
    busy.value = false;
  }
}

async function saveSupply(a) {
  if (!team.value || supplyBusy.value) return;
  const draft = supplyDraft.value[a.id];
  if (!draft) return;
  supplyBusy.value = a.id;
  err.value = "";
  try {
    const data = await api("/api/admin/desk", {
      action: "supply",
      team_id: team.value.id,
      user_id: a.id,
      cards: draft.cards,
      away_morale: draft.away,
    });
    const raw = { ...data };
    delete raw.lines;
    view.value = raw;
    deskRaw = JSON.stringify(raw);
    const next = (raw.accounts || []).find((x) => x.id === a.id);
    if (next) {
      supplyDraft.value = {
        ...supplyDraft.value,
        [a.id]: {
          cards: String(next.card_max ?? draft.cards),
          away: String(next.away_morale ?? draft.away),
        },
      };
    }
  } catch (e) {
    err.value = e.message;
  } finally {
    supplyBusy.value = 0;
  }
}

async function makeTeam() {
  await send("team", {
    organizer_id: Number(organizerId.value),
    country_id: Number(countryId.value),
    name: newName.value,
  });
  teamId.value = view.value.teams[view.value.teams.length - 1]?.id || teamId.value;
}

async function renameSquad(name) {
  await send("rename", { team_id: team.value.id, name });
  if (err.value) throw new Error(err.value);
}

async function inviteMember(username) {
  await send("invite", { team_id: team.value.id, username });
  if (err.value) throw new Error(err.value);
}

async function kickMember(member) {
  await send("kick", { team_id: team.value.id, user_id: member.id });
  if (err.value) throw new Error(err.value);
}

async function setTask(state) {
  await send("task", { team_id: team.value.id, state });
  if (err.value) throw new Error(err.value);
}

function toggleCall(id) {
  const n = Number(id);
  called.value = called.value.includes(n)
    ? called.value.filter((x) => x !== n)
    : called.value.concat(n);
}

function runOn(c, op) {
  if (!team.value || busy.value) return;
  if (op === "open") {
    sendOpen(0);
    return;
  }
  const task = team.value.task;
  const fight = op === "attack" || op === "clear";
  if (task !== "run" && !fight) {
    err.value = task === "pause" ? "编队任务暂停着，先继续" : "先开始编队任务";
    return;
  }
  const mine = op === "move" || op === "attack" || op === "clear"
    ? called.value.filter((id) => members.value.some((a) => a.id === id))
    : [];
  const names = members.value.filter((a) => mine.includes(a.id)).map((a) => a.username || "成员").join("、");
  const lead = task === "run" ? "" : (task === "pause" ? "指挥编队暂停着。继续并" : "指挥编队还没开启。开启并");
  if (op === "attack") {
    const owner = c.owner ? (view.value.countries.find((x) => x.id === c.owner)?.name || c.owner) : "归属未知";
    const crowd = names ? `只让 ${names} 走` : "队里在线的号会一起走";
    if (!window.confirm(`${lead}攻打 ${c.name}（${owner}）？${crowd}。敌城有人就打，空城会占领。一次最多走进 8 座城。`)) return;
  }
  if (op === "clear") {
    const crowd = names ? `只给 ${names} 排` : "队里已加入的号都会排";
    if (!window.confirm(`${lead}清城 ${c.name}？${crowd}。留空 UID，按各号自己的清城页数和恢复卡打整座城。`)) return;
  }
  if (op === "morale") {
    if (!window.confirm("用体力补士气？人要在本国首都或相邻城，体力要大于 70。")) return;
    send("command", { team_id: team.value.id, op: "morale", city_id: 0 });
    return;
  }
  const body = { team_id: team.value.id, op, city_id: c.id };
  if (mine.length) body.user_ids = mine;
  if (lead) {
    setTask("run").then(() => {
      if (err.value || !team.value || team.value.task !== "run") return;
      send("command", body);
    }).catch(() => {});
    return;
  }
  send("command", body);
}

function hitPerson(p, together) {
  if (!team.value || !city.value || busy.value || !p || !p.uid) return;
  const task = team.value.task;
  if (task === "pause") {
    err.value = "编队任务暂停着，先继续";
    return;
  }
  const who = p.name || p.uid;
  const lead = task === "run" ? "" : "指挥编队还没开启。开启并";
  const how = together ? "编队里还在的人一起进攻" : "用当前登录的这个号自己打";
  if (!window.confirm(`${lead}${how} ${who}？`)) return;
  const body = {
    team_id: team.value.id,
    op: "attack",
    city_id: city.value.id,
    uid: String(p.uid),
    solo: !together,
  };
  if (task !== "run") {
    setTask("run").then(() => {
      if (err.value || !team.value || team.value.task !== "run") return;
      send("command", body);
    }).catch(() => {});
    return;
  }
  send("command", body);
}

function sendOpen(page) {
  if (!team.value || !city.value || busy.value) return;
  if (team.value.task === "pause") {
    err.value = "编队任务暂停着，先继续";
    return;
  }
  lookOn.value = true;
  lookCity.value = city.value.id;
  lookPage.value = page;
  asked.value = city.value.id;
  const body = { team_id: team.value.id, op: "open", city_id: city.value.id };
  if (page > 0) body.page = page;
  send("command", body);
}

function turnLook(step) {
  if (busy.value) return;
  const next = lookPage.value + step;
  if (next < 0) return;
  if (lookLocal.value) {
    if (next >= lookPages.value) return;
    lookPage.value = next;
    return;
  }
  if (step > 0 && !lookNext.value) return;
  sendOpen(next);
}

function placeAct(ev) {
  const map = mapSvg.value && mapSvg.value.parentElement;
  if (!map || !ev || typeof ev.clientX !== "number") {
    actAt.value = null;
    return;
  }
  const box = map.getBoundingClientRect();
  const halfW = 160;
  const halfH = 52;
  actAt.value = {
    x: Math.min(box.width - 8 - halfW, Math.max(8 + halfW, ev.clientX - box.left)),
    y: Math.min(box.height - 8 - halfH, Math.max(8 + halfH, ev.clientY - box.top)),
  };
}

function pick(c, ev) {
  cityId.value = c.id;
  actOn.value = true;
  placeAct(ev);
  err.value = "";
  shieldClick = true;
  setTimeout(() => { shieldClick = false; }, 0);
}

function keepOpen(e) {
  if (!shieldClick) return;
  e.preventDefault();
  e.stopPropagation();
}

function pickCity(c, ev) {
  if (dragMoved || !c) return;
  pick(c, ev);
}

function useTool(op) {
  if (!city.value) return;
  if (op === "open") actOn.value = false;
  runOn(city.value, op);
}

onMounted(() => {
  refresh();
  timer = setInterval(refresh, 3000);
  seatTimer = setInterval(() => { loadSeats().catch(() => {}); }, 1000);
});
onUnmounted(() => {
  clearInterval(timer);
  clearInterval(seatTimer);
  onMapUp();
  if (camFrame) cancelAnimationFrame(camFrame);
});
</script>

<template>
  <h2>指挥测试</h2>
  <p class="muted">编队名称默认是国战编队，可以改。创建后填写对方账号发出邀请。对方接受前是等待加入，接受后是已加入。退出或被踢出后，这一行不再显示。名单上另显示在线或离线、当前所在城市，以及这个号配置的最多恢复卡。城市用保活已经记下的位置，页面每秒看一次。指挥者可以踢人。管理在这个测试页。初级、中级、高级、高级pro 登录后可以在自己的页面看到国战组队。监控等级看不到。编队任务有开始、暂停和结束。结束之后队员还在，下次可以直接再开始。进行中或暂停时，已加入的号自己的攻打和日常先停，退出或任务结束后再继续。下面是这一次任务的现场战报，最近 50 条，可以按人和结果筛。重新开始、重新点攻打，或者有人加入、退出、被踢，这些记录就清掉。结束之后战报还留着。打不过仍记在原来的战败库。有人被打回去时，没在战败库里的队员会先打这个敌人。点地图上的城，弹出移动、攻打或打开。按住地图拖动，滚轮或双指缩放。点中的城市亮一圈，成员所在的城市也有一圈，人走到哪就跟到哪。指挥者自己会做。已加入的号才会跟着做。右边勾选成员，勾了就只调动勾上的人，不勾是全队一起做。移动只走路。补士气只在本国首都和相邻城，体力要大于 70。攻打会走进敌方城，有人就打，空城会占领，一次最多 8 座城。打开城市在地图上弹出城里的人，一页 15 人，下面可以翻页。敌我都看，并写出城里一共有多少人，打开本身不打，指挥编队还没开启也能打开。名单每行右边有单人进攻和一起进攻。单人进攻用当前登录的这个号自己打这一行的人。一起进攻让编队里还在的人一起打这一行的人，已退出的不参加。攻打或清城如果还没开启，会先问要不要开启。关闭左边可以清城，按各号自己的清城配置打整座城。勾了专门打官员的号只打官员，这一页没有就翻下一页。右边已加入的队员可以改这个号自己的清城恢复卡上限，以及城外士气低于多少时开一张恢复卡。</p>
  <p v-if="err" class="err">{{ err }}</p>
  <div class="desk-manage">
    <form class="lock-row" @submit.prevent="makeTeam()">
      <label>指挥者
        <select v-model="organizerId" required>
          <option value="" disabled>选一个已绑定攻打 QQ 的号</option>
          <option v-for="a in accounts" :key="a.id" :value="String(a.id)">
            {{ a.username }} · {{ a.region ? a.region + "区" : "区号未记" }} · {{ a.country_name || "国家未确认" }}
          </option>
        </select>
      </label>
      <label>国家
        <select v-model="countryId" required>
          <option value="" disabled>选国家</option>
          <option v-for="c in view.countries" :key="c.id" :value="String(c.id)">{{ c.name }}</option>
        </select>
      </label>
      <label>编队名称
        <input v-model="newName" maxlength="16" placeholder="国战编队" />
      </label>
      <button type="submit" :disabled="busy">创建编队</button>
    </form>
    <div class="lock-row">
      <label>当前编队
        <select v-model.number="teamId">
          <option :value="0">还没有编队</option>
          <option v-for="t in view.teams" :key="t.id" :value="t.id">
            {{ t.name || "国战编队" }} · {{ t.region }}区 {{ t.country_name || t.country_id }} · {{ byId[t.organizer_id]?.username || "指挥者" }}
          </option>
        </select>
      </label>
      <button v-if="team" type="button" class="ghost" :disabled="busy" @click="send('drop', { team_id: team.id })">解散</button>
    </div>
    <SquadPanel
      v-if="squad"
      lead
      :squad="squad"
      :busy="busy"
      :rename-squad="renameSquad"
      :invite-member="inviteMember"
      :kick-member="kickMember"
      :set-task="setTask"
    />
  </div>
  <div class="desk">
    <div
      class="desk-map"
      :class="{ 'is-drag': mapDrag }"
      @wheel.prevent="onMapWheel"
      @pointerdown="onMapDown">
      <svg v-if="view.cities.length" ref="mapSvg" role="img" aria-label="城市地图">
        <line v-for="e in edges" :key="e.id" :x1="e.x1" :y1="e.y1" :x2="e.x2" :y2="e.y2" />
        <g v-for="c in view.cities" :key="c.id" :data-city="c.id" @click="pickCity(c, $event)">
          <circle
            v-if="seated[c.id]"
            class="desk-ring desk-ring-seat"
            :cx="c.x" :cy="c.y" :r="ringR(c, 'seat')">
            <title>{{ seated[c.id].join("、") }}</title>
          </circle>
          <circle
            v-if="c.id === cityId"
            class="desk-ring desk-ring-hold"
            :cx="c.x" :cy="c.y" :r="ringR(c, 'pick')" />
          <circle
            v-if="c.id === cityId"
            class="desk-ring desk-ring-pick"
            :cx="c.x" :cy="c.y" :r="ringR(c, 'pick')" />
          <circle
            :cx="c.x" :cy="c.y" :r="c.capital || c.id === 9101 ? 9 : 5.5"
            :fill="fill(c.owner)"
            :stroke="c.id === cityId ? '#1a1a1a' : (canSupply(c) ? '#2f6f4e' : '#fff')"
            :stroke-width="c.id === cityId ? 2.4 : 1">
            <title>{{ c.name }} {{ c.id }}<template v-if="seated[c.id]"> · {{ seated[c.id].join("、") }}</template></title>
          </circle>
          <text :x="c.lx || c.x + 8" :y="c.ly || c.y + 3" text-anchor="middle">{{ c.name }}</text>
        </g>
      </svg>
      <p v-else class="muted">城市目录还没装上。</p>
      <div
        v-if="actOn && city && !lookOn"
        class="desk-act"
        :style="actStyle"
        role="dialog"
        :aria-label="city.name + ' 的操作'"
        @pointerdown.stop
        @click.capture="keepOpen"
        @wheel.stop>
        <div class="desk-pop-head">
          <h3>{{ city.name }} {{ city.id }}</h3>
          <button type="button" class="ghost" @click="actOn = false">关闭</button>
        </div>
        <p v-if="canSupply(city)" class="muted">这里可以用体力补士气</p>
        <div class="desk-tools" role="group" aria-label="操作">
          <button type="button" :disabled="busy" @click="useTool('move')">移动</button>
          <button type="button" :disabled="busy" @click="useTool('attack')">攻打</button>
          <button type="button" :disabled="busy" @click="useTool('open')">打开</button>
          <button v-if="canSupply(city)" type="button" class="ghost" :disabled="busy" @click="useTool('morale')">补士气</button>
        </div>
      </div>
      <div
        v-if="lookOn && city"
        class="desk-pop"
        role="dialog"
        aria-label="城里的人"
        @pointerdown.stop
        @wheel.stop>
        <div class="desk-pop-head">
          <h3>打开 {{ city.name }}</h3>
          <div class="desk-pop-actions">
            <button type="button" :disabled="busy" @click="runOn(city, 'clear')">清城</button>
            <button type="button" class="ghost" @click="lookOn = false">关闭</button>
          </div>
        </div>
        <p class="muted">城里共 {{ !lookBag || lookBag.count == null ? "人数未知" : lookBag.count + " 人" }}<template v-if="lookBag && lookBag.owner_name"> · 归属 {{ lookBag.owner_name }}</template> · 这一页 {{ lookRows.length }} 人</p>
        <p v-if="opening" class="muted">{{ opening }}</p>
        <p v-else-if="lookWaiting" class="muted">正在打开第 {{ lookPage + 1 }} 页。</p>
        <p v-else-if="lookBag" class="muted">{{ lookBag.note }}</p>
        <div class="desk-pop-body">
          <table v-if="lookRows.length">
            <thead>
              <tr><th>名字</th><th>阵营</th><th>等级</th><th>士气</th><th>战力</th><th></th><th></th></tr>
            </thead>
            <tbody>
              <tr v-for="p in lookRows" :key="p.uid">
                <td>{{ p.name || "—" }}</td>
                <td>{{ sideOf(p) }}</td>
                <td>{{ p.lvl }}</td>
                <td>{{ p.morale }}</td>
                <td>{{ p.power }}</td>
                <td>{{ p.vip ? "VIP" : "" }}<template v-if="p.officer"> 官职{{ p.officer }}</template></td>
                <td class="desk-hit">
                  <button type="button" :disabled="busy || !p.uid" @click="hitPerson(p, false)">单人进攻</button>
                  <button type="button" :disabled="busy || !p.uid" @click="hitPerson(p, true)">一起进攻</button>
                </td>
              </tr>
            </tbody>
          </table>
          <p v-else-if="!lookWaiting && !opening" class="muted">这一页没有人。</p>
        </div>
        <p class="muted pager">
          <button type="button" class="ghost" :disabled="lookPage <= 0 || busy" @click="turnLook(-1)">上一页</button>
          第 {{ lookPage + 1 }}<template v-if="lookPages"> / {{ lookPages }}</template> 页
          <button type="button" class="ghost" :disabled="!lookNext || busy" @click="turnLook(1)">下一页</button>
        </p>
      </div>
    </div>
    <div class="desk-side">
      <div v-if="team && members.length" class="desk-call">
        <p class="muted">勾选就只调动勾上的人。不勾选是全队一起做。点地图上的城，再选移动、攻打或打开。还没开启指挥编队也可以打开。攻打和清城会先问要不要开启。</p>
        <p class="muted">清城卡是这个号最多用几张恢复卡，清城按这个数打。士气低于这个数，且人不在本国首都和相邻城时，订单一开始会开一张恢复卡。填 0 不补。不是高级或高级pro时，战斗里仍按 100。</p>
        <div v-for="a in members" :key="'call' + a.id" class="desk-member">
          <label class="desk-member-pick">
            <input type="checkbox" :checked="called.includes(a.id)" @change="toggleCall(a.id)" />
            <span class="desk-member-main">
              <span class="who">{{ a.username }}</span>
              <span class="muted">{{ a.id === team.organizer_id ? "指挥者 · " : "" }}{{ a.here || "城市未知" }}</span>
            </span>
          </label>
          <form v-if="supplyDraft[a.id]" class="desk-supply" @submit.prevent="saveSupply(a)">
            <label>清城卡
              <input v-model="supplyDraft[a.id].cards" class="mins" inputmode="numeric" autocomplete="off" required />
            </label>
            <label>士气低于
              <input v-model="supplyDraft[a.id].away" class="mins" inputmode="numeric" autocomplete="off" required />
            </label>
            <button type="submit" class="ghost" :disabled="supplyBusy === a.id">保存</button>
          </form>
        </div>
      </div>
      <ul v-if="lines.length" class="desk-lines">
        <li v-for="(line, i) in lines" :key="i">{{ line }}</li>
      </ul>
    </div>
  </div>
  <section v-if="team" class="desk-hits" aria-label="攻打状态">
    <div class="squad-head">
      <h3 class="squad-title">攻打状态</h3>
      <p class="muted squad-meta">最近 50 条，{{ hitTotal }} 条在当前筛选里</p>
    </div>
    <form class="lock-row" @submit.prevent="hitPage = 1; loadHits().catch((e) => (err = e.message))">
      <label>队员
        <input v-model="hitWho" placeholder="账号" />
      </label>
      <label>结果
        <select v-model="hitResult">
          <option value="">全部</option>
          <option value="win">打过</option>
          <option value="lose">打不过</option>
          <option value="repel">击退</option>
          <option value="down">被打</option>
          <option value="sweep">扫荡</option>
          <option value="atk">攻击</option>
        </select>
      </label>
      <label>关键字
        <input v-model="hitQ" placeholder="敌人、城市" />
      </label>
      <button type="submit" class="ghost">筛选</button>
    </form>
    <p v-if="!hits.length" class="muted">还没有攻打状态。编队打起来之后，新的战报会出现在这里。</p>
    <ul v-else class="hit-list">
      <li v-for="row in hits" :key="row.id" :class="'hit-' + row.result">
        <span class="hit-at">{{ row.at }}</span>
        <span class="who">{{ row.username }}</span>
        <span class="hit-result">{{ row.result_text }}</span>
        <span>{{ row.enemy_name || row.enemy_uid || "敌人" }}</span>
        <span v-if="row.hurt != null">敌方损失 {{ row.hurt }}</span>
        <span v-if="row.loss != null">我方损失 {{ row.loss }}</span>
        <span v-if="row.city_name || row.city_id" class="muted">{{ row.city_name || row.city_id }}</span>
        <span v-if="row.pressing" class="hit-press">正在打队员</span>
        <span v-if="row.detail" class="muted hit-detail">{{ row.detail }}</span>
      </li>
    </ul>
    <p v-if="hitPages > 1" class="muted pager">
      <button type="button" class="ghost" :disabled="hitPage <= 1" @click="hitPage -= 1; loadHits().catch((e) => (err = e.message))">上一页</button>
      第 {{ hitPage }} / {{ hitPages }} 页
      <button type="button" class="ghost" :disabled="hitPage >= hitPages" @click="hitPage += 1; loadHits().catch((e) => (err = e.message))">下一页</button>
    </p>
  </section>
</template>
