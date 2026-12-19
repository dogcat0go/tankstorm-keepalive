<script setup>
import { computed, onMounted, onUnmounted, ref, watch } from "vue";
import "./base.css";
import MarkdownDoc from "./components/MarkdownDoc.vue";
import BattleReport from "./components/BattleReport.vue";
import DeskPage from "./components/DeskPage.vue";
import HiddenMark from "./components/HiddenMark.vue";

const me = ref(null);
const username = ref("");
const password = ref("");
const err = ref("");
const cities = ref([]);
const members = ref([]);
const openMember = ref(0);
const loginView = ref({});
const openExpiry = ref(0);
const expiryDraft = ref({});
const expiryBusy = ref(0);
const expiryErr = ref({});
const expiryNote = ref({});
const openTier = ref(0);
const tierDraft = ref({});
const tierBusy = ref(0);
const deskBusy = ref(0);
const tierErr = ref({});
const tierNote = ref({});
const openPwd = ref(0);
const openFight = ref(0);
const fightView = ref({});
const fightPage = ref({});
const fightErr = ref({});
const fightBusy = ref(0);
const pwdDraft = ref({});
const pwdBusy = ref(0);
const pwdErr = ref({});
const pwdNote = ref({});
const TIERS = ["初级", "中级", "高级", "高级pro", "监控"];
const clearing = ref(0);
const deleting = ref(0);
const memberErr = ref("");
const creating = ref(false);
const newName = ref("");
const newPassword = ref("");
const newTier = ref("初级");
const newExpiry = ref("");
const createErr = ref("");
const createNote = ref("");
const stormNotes = ref({});
const stormErr = ref({});
const fighters = ref([]);
const scanGap = ref("300");
const quietStart = ref("");
const quietEnd = ref("");
const scanRanges = ref([]);
const scanNote = ref("");
const scanQuiet = ref(false);
const memberQ = ref("");
const memberRegion = ref("");
const memberOnline = ref("");
const memberTier = ref("");
const memberBind = ref("");
const memberSort = ref("id");
const memberDir = ref("asc");
const fighterQ = ref("");
const fighterRegion = ref("");
const fighterOnline = ref("");
const fighterSort = ref("id");
const fighterDir = ref("asc");
const sheet = ref("members");
const showExpired = ref(false);
const memberPage = ref(1);
const fighterPage = ref(1);
const logQq = ref("");
const logDays = ref("3");
const logView = ref(null);
const logBusy = ref(false);
const logErr = ref("");
const scanLogin = ref(null);
const scanQr = ref("");
const scanErr = ref("");
const featureTitle = ref("");
const featureTier = ref("高级pro");
const featureText = ref("");
const featureImages = ref([]);
const featurePushId = ref(0);
const featurePushedAt = ref("");
const featureBusy = ref(false);
const featureErr = ref("");
const featureNote = ref("");
const PAGE = 20;
let fighterTimer = 0;
let scanTimer = 0;
const TIER_RANK = { 初级: 1, 中级: 2, 高级: 3, 高级pro: 4 };

async function api(path, body) {
  const r = await fetch(path, {
    method: body ? "POST" : "GET",
    credentials: "same-origin",
    headers: body ? { "Content-Type": "application/json" } : {},
    body: body ? JSON.stringify(body) : undefined,
  });
  const data = await r.json().catch(() => ({}));
  if (r.status === 401 && path !== "/api/login") me.value = null;
  if (!r.ok) throw new Error(data.error || "请求失败");
  return data;
}

function cityLabel(c) {
  const same = cities.value.filter((x) => x.name === c.name).length;
  return same > 1 ? c.name + " " + c.id : c.name;
}

function procText(p) {
  if (!p) return "没在跑";
  if (!p.online) return p.detail || "没在跑";
  if (p.paused && p.phase !== "login") return p.detail || "已暂停";
  return p.detail || "空闲，等订单";
}

const fighterMap = computed(() => {
  const map = {};
  for (const f of fighters.value) map[f.user_id] = f;
  return map;
});

const memberMap = computed(() => {
  const map = {};
  for (const m of members.value) map[m.id] = m;
  return map;
});

const regionOptions = computed(() => {
  const set = new Set();
  for (const m of members.value) {
    if (m.region) set.add(Number(m.region));
  }
  for (const f of fighters.value) {
    if (f.region) set.add(Number(f.region));
  }
  return [...set].sort((a, b) => a - b);
});

function fighterOf(userId) {
  return fighterMap.value[userId] || null;
}

function regionOf(row) {
  if (row.region) return Number(row.region);
  const m = memberMap.value[row.user_id || row.id];
  return m && m.region ? Number(m.region) : 0;
}

function regionText(row) {
  const n = regionOf(row);
  return n ? n + "区" : "—";
}

function onlineOf(row) {
  if (row.online) return true;
  const f = fighterOf(row.id || row.user_id);
  return !!(f && f.online);
}

function sortHint(col, key, dir) {
  if (col !== key) return "";
  return dir === "asc" ? " ↑" : " ↓";
}

function toggleSort(which, col) {
  const sortRef = which === "m" ? memberSort : fighterSort;
  const dirRef = which === "m" ? memberDir : fighterDir;
  if (sortRef.value === col) {
    dirRef.value = dirRef.value === "asc" ? "desc" : "asc";
  } else {
    sortRef.value = col;
    dirRef.value = col === "online" ? "desc" : "asc";
  }
}

function hitQuery(q, ...parts) {
  const s = q.trim().toLowerCase();
  if (!s) return true;
  return parts.some((p) => String(p || "").toLowerCase().includes(s));
}

function hitRegion(sel, region) {
  if (!sel) return true;
  return String(Number(region) || 0) === sel;
}

function hitOnline(sel, on) {
  if (!sel) return true;
  return sel === "on" ? !!on : !on;
}

function beijingDay() {
  return new Intl.DateTimeFormat("en-CA", {
    timeZone: "Asia/Shanghai",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).format(new Date());
}

function expiryDay(expiresAt) {
  const matched = String(expiresAt || "").trim().match(/^(\d{4})-(\d{1,2})-(\d{1,2})(?!\d)/);
  if (!matched) return "";
  const y = Number(matched[1]);
  const mo = Number(matched[2]);
  const d = Number(matched[3]);
  const dt = new Date(Date.UTC(y, mo - 1, d));
  if (dt.getUTCFullYear() !== y || dt.getUTCMonth() !== mo - 1 || dt.getUTCDate() !== d) return "";
  return y + "-" + String(mo).padStart(2, "0") + "-" + String(d).padStart(2, "0");
}

function accountExpired(expiresAt) {
  const text = String(expiresAt || "").trim();
  if (!text) return false;
  const day = expiryDay(text);
  if (!day) return true;
  return day < beijingDay();
}

function memberExpired(m) {
  return accountExpired(m && m.expires_at);
}

function fighterExpired(f) {
  return memberExpired(memberMap.value[f.user_id]);
}

function keepAccount(expired) {
  return showExpired.value || !expired;
}

function cmpVal(a, b, dir) {
  let n = 0;
  if (typeof a === "string" || typeof b === "string") n = String(a).localeCompare(String(b), "zh");
  else if (a < b) n = -1;
  else if (a > b) n = 1;
  return dir === "desc" ? -n : n;
}

function memberKey(m, col) {
  if (col === "username") return m.username || "";
  if (col === "tier") return TIER_RANK[m.tier] || 0;
  if (col === "expires") {
    const raw = (m.expires_at || "").trim();
    return expiryDay(raw) || raw || "9999-99-99";
  }
  if (col === "qq") return m.attack_qq || "";
  if (col === "region") return regionOf(m) || 9999;
  if (col === "online") return onlineOf(m) ? 1 : 0;
  return m.id;
}

function fighterKey(f, col) {
  if (col === "username") return f.username || "";
  if (col === "qq") return String(f.qq || "");
  if (col === "region") return regionOf(f) || 9999;
  if (col === "online") return f.online ? 1 : 0;
  if (col === "here") return f.here || "";
  return f.user_id;
}

function memberBound(m) {
  return !!String((m && m.attack_qq) || "").trim();
}

function memberPasses(m) {
  const bind = memberBind.value;
  return hitQuery(memberQ.value, m.username, m.attack_qq, m.qq_target)
    && hitRegion(memberRegion.value, m.region)
    && hitOnline(memberOnline.value, onlineOf(m))
    && (!memberTier.value || (m.tier || "初级") === memberTier.value)
    && (!bind || (bind === "only" ? !memberBound(m) : memberBound(m)));
}

function fighterPasses(f) {
  return hitQuery(fighterQ.value, f.username, f.qq)
    && hitRegion(fighterRegion.value, regionOf(f))
    && hitOnline(fighterOnline.value, f.online);
}

const shownMembers = computed(() => {
  const rows = members.value.filter((m) => memberPasses(m) && keepAccount(memberExpired(m)));
  const col = memberSort.value;
  const dir = memberDir.value;
  rows.sort((a, b) => cmpVal(memberKey(a, col), memberKey(b, col), dir) || a.id - b.id);
  return rows;
});

const shownFighters = computed(() => {
  const rows = fighters.value.filter((f) => fighterPasses(f) && keepAccount(fighterExpired(f)));
  const col = fighterSort.value;
  const dir = fighterDir.value;
  rows.sort((a, b) => cmpVal(fighterKey(a, col), fighterKey(b, col), dir) || a.user_id - b.user_id);
  return rows;
});

const hiddenExpiredMembers = computed(() => (
  showExpired.value ? 0 : members.value.filter((m) => memberPasses(m) && memberExpired(m)).length
));

const hiddenExpiredFighters = computed(() => (
  showExpired.value ? 0 : fighters.value.filter((f) => fighterPasses(f) && fighterExpired(f)).length
));

function pageOf(rows, page) {
  const pages = Math.max(1, Math.ceil(rows.length / PAGE));
  const cur = Math.min(Math.max(1, page), pages);
  const start = (cur - 1) * PAGE;
  return {
    page: cur,
    pages,
    rows: rows.slice(start, start + PAGE),
    from: rows.length ? start + 1 : 0,
    to: Math.min(start + PAGE, rows.length),
  };
}

const memberView = computed(() => pageOf(shownMembers.value, memberPage.value));
const fighterView = computed(() => pageOf(shownFighters.value, fighterPage.value));

watch([memberQ, memberRegion, memberOnline, memberTier, memberBind, memberSort, memberDir, showExpired], () => {
  memberPage.value = 1;
});
watch([fighterQ, fighterRegion, fighterOnline, fighterSort, fighterDir, showExpired], () => {
  fighterPage.value = 1;
});

const memberFilterOn = computed(() =>
  !!(memberQ.value || memberRegion.value || memberOnline.value || memberTier.value || memberBind.value));
const fighterFilterOn = computed(() =>
  !!(fighterQ.value || fighterRegion.value || fighterOnline.value));

function clearMemberFilters() {
  memberQ.value = "";
  memberRegion.value = "";
  memberOnline.value = "";
  memberTier.value = "";
  memberBind.value = "";
  showExpired.value = false;
}

function clearFighterFilters() {
  fighterQ.value = "";
  fighterRegion.value = "";
  fighterOnline.value = "";
  showExpired.value = false;
}

async function loadCities() {
  const data = await api("/api/cities");
  cities.value = data.items || [];
}

async function loadScan() {
  const data = await api("/api/scan-plan");
  scanGap.value = String(data.gap_sec ?? 300);
  quietStart.value = data.quiet_start || "";
  quietEnd.value = data.quiet_end || "";
  scanQuiet.value = !!data.quiet_now;
  scanRanges.value = (data.ranges || []).map((row) => ({
    city_id: String(row.city_id),
    city_name: row.city_name || "",
    pages: row.pages || `${row.start_page}-${row.end_page}`,
  }));
}

async function saveScan() {
  err.value = "";
  scanNote.value = "";
  const data = await api("/api/scan-plan", {
    gap_sec: scanGap.value,
    quiet_start: quietStart.value,
    quiet_end: quietEnd.value,
    ranges: scanRanges.value.map((row) => ({
      city_id: row.city_id,
      pages: row.pages,
    })),
  });
  scanGap.value = String(data.gap_sec ?? 300);
  quietStart.value = data.quiet_start || "";
  quietEnd.value = data.quiet_end || "";
  scanQuiet.value = !!data.quiet_now;
  scanRanges.value = (data.ranges || []).map((row) => ({
    city_id: String(row.city_id),
    city_name: row.city_name || "",
    pages: row.pages || `${row.start_page}-${row.end_page}`,
  }));
  scanNote.value = "已保存。正在跑的扫描进程下一轮按这个间隔和名单翻页";
}

function addScanCity() {
  scanRanges.value.push({ city_id: "", city_name: "", pages: "0-0" });
}

function paintFeature(data) {
  featureTitle.value = data.title || "";
  featureTier.value = TIERS.includes(data.tier) ? data.tier : "高级pro";
  featureText.value = data.text || "";
  featureImages.value = data.images || [];
  featurePushId.value = Number(data.id) || 0;
  featurePushedAt.value = data.pushed_at || "";
}

async function loadFeature() {
  paintFeature(await api("/api/feature"));
}

async function saveFeature() {
  featureErr.value = "";
  featureNote.value = "";
  featureBusy.value = true;
  try {
    paintFeature(await api("/api/admin/feature", {
      title: featureTitle.value,
      tier: featureTier.value,
      text: featureText.value,
    }));
    featureNote.value = "已保存。还没推送的话，这一档的会员看不到。";
  } catch (e) {
    featureErr.value = e.message;
  } finally {
    featureBusy.value = false;
  }
}

async function pushFeature() {
  featureErr.value = "";
  featureNote.value = "";
  featureBusy.value = true;
  try {
    paintFeature(await api("/api/admin/feature/push", {
      title: featureTitle.value,
      tier: featureTier.value,
      text: featureText.value,
    }));
    featureNote.value = "已推送。只有这一档的会员打开页面才会看到。";
  } catch (e) {
    featureErr.value = e.message;
  } finally {
    featureBusy.value = false;
  }
}

function readImage(file) {
  if (file.size > 1_500_000) return Promise.reject(new Error("图片太大，请换一张小一点的"));
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      const text = String(reader.result || "");
      const cut = text.indexOf(",");
      resolve(cut >= 0 ? text.slice(cut + 1) : text);
    };
    reader.onerror = () => reject(new Error("图片读不出来"));
    reader.readAsDataURL(file);
  });
}

async function addFeatureImage(ev) {
  const input = ev.target;
  const file = input.files && input.files[0];
  input.value = "";
  if (!file) return;
  featureErr.value = "";
  featureNote.value = "";
  featureBusy.value = true;
  try {
    const data = await readImage(file);
    paintFeature(await api("/api/admin/feature/image", { data }));
  } catch (e) {
    featureErr.value = e.message;
  } finally {
    featureBusy.value = false;
  }
}

async function dropFeatureImage(name) {
  featureErr.value = "";
  featureNote.value = "";
  featureBusy.value = true;
  try {
    paintFeature(await api("/api/admin/feature/image/delete", { name }));
  } catch (e) {
    featureErr.value = e.message;
  } finally {
    featureBusy.value = false;
  }
}

async function refreshFighters() {
  const data = await api("/api/admin/fighters");
  fighters.value = data.fighters || [];
}

function orderStatus(status) {
  return {
    pending: "排队",
    running: "正在打",
    blocked: "等通路",
    wait: "等再打",
    done: "已打完",
    failed: "没打成",
    ended: "已结束",
  }[status] || status || "—";
}

function orderWho(it) {
  if (!it || it.label === "清城") return "清城";
  const name = it.name ? it.name + " " : "";
  return (name + (it.uid || "")).trim() || "—";
}

function orderWhere(it) {
  if (!it) return "—";
  if (it.kind === "modo") return "摩多";
  if (it.city_name) return it.city_name;
  return it.city_id ? String(it.city_id) : "—";
}

function beatText(it) {
  if (!it || it.beats == null || it.beats === "") return "—";
  return String(it.beats);
}

function accountLine(accounts) {
  const names = (accounts || []).map((item) => item.username).filter(Boolean);
  return names.length ? names.join("、") : "—";
}

function clearWaitLine(accounts) {
  return (accounts || []).map((item) => {
    const wait = item.clear_wait ? item.clear_wait + " 分钟后再打" : "空了就结束";
    return (item.username || "这个账号") + " " + wait;
  }).join("，");
}

async function loadQqLog() {
  if (!logQq.value) return;
  logBusy.value = true;
  logErr.value = "";
  try {
    logView.value = await api(
      "/api/admin/qq-log?qq=" + encodeURIComponent(logQq.value)
      + "&days=" + encodeURIComponent(logDays.value));
  } catch (e) {
    logErr.value = e.message;
  } finally {
    logBusy.value = false;
  }
}

function openQqLog(row) {
  logQq.value = String((row && row.qq) || "");
  logView.value = null;
  logErr.value = "";
  loadQqLog();
}

function closeQqLog() {
  logQq.value = "";
  logView.value = null;
  logErr.value = "";
}

function pickLogDays(days) {
  logDays.value = days;
  loadQqLog();
}

function paintMembers(rows) {
  members.value = (rows || []).map((m) => ({
    ...m,
    storm_cap_text: m.storm_cap == null ? "" : String(m.storm_cap),
  }));
}

async function loadMembers() {
  const data = await api("/api/admin/members");
  paintMembers(data.members);
}

async function saveWatch(m, event) {
  const on = !!(event.target && event.target.checked);
  err.value = "";
  try {
    const data = await api("/api/admin/members/watch", { user_id: m.id, on });
    paintMembers(data.members);
  } catch (e) {
    if (event.target) event.target.checked = !!m.watch_on;
    err.value = e.message || "请求失败";
  }
}

async function saveSoulToken(m, event) {
  const on = !!(event.target && event.target.checked);
  err.value = "";
  try {
    const data = await api("/api/admin/members/soul-token", { user_id: m.id, on });
    paintMembers(data.members);
  } catch (e) {
    if (event.target) event.target.checked = !!m.soul_token_on;
    err.value = e.message || "请求失败";
  }
}

async function saveStormCap(m) {
  err.value = "";
  stormErr.value = { ...stormErr.value, [m.id]: "" };
  try {
    const data = await api("/api/admin/members/storm-cap", {
      user_id: m.id,
      cap: String(m.storm_cap_text ?? "").trim(),
    });
    paintMembers(data.members);
    const saved = members.value.find((row) => row.id === m.id);
    stormNotes.value = {
      ...stormNotes.value,
      [m.id]: saved && Number(saved.storm_cap) > 0
        ? "已保存，每天上限 " + saved.storm_cap + " 次"
        : "已保存，不拒绝",
    };
  } catch (e) {
    const message = e.message || "请求失败";
    err.value = message;
    stormErr.value = { ...stormErr.value, [m.id]: message };
    m.storm_cap_text = m.storm_cap == null ? "" : String(m.storm_cap);
  }
}

function cityName(id) {
  const hit = cities.value.find((c) => String(c.id) === String(id));
  return hit ? cityLabel(hit) : "";
}

function retreatText(mode, hops, city, fail) {
  let text = "不后退";
  if (mode === "hops") text = "后退 " + hops + " 座，朝向 " + (cityName(city) || "马奇诺");
  else if (mode === "city") text = "退到 " + (cityName(city) || city || "—");
  if ((mode === "hops" || mode === "city") && fail) text += "，没打成也退";
  return text;
}

function clearPages(m) {
  return m.clear_mode === "range" ? "第 " + m.clear_from + " 到 " + m.clear_to + " 页" : "前5页";
}

function prioText(m) {
  const rows = m.clear_priority || [];
  if (!rows.length) return "无";
  return rows.map((row) => row.uid + "（" + row.rank + "）").join("、");
}

function prioTypeText(m) {
  const bits = [];
  if (m.clear_prio_vip) bits.push("VIP");
  if (m.clear_prio_officer) bits.push("官员");
  return bits.length ? bits.join("、") : "无";
}

function toggleMember(id) {
  openMember.value = openMember.value === id ? 0 : id;
  if (openMember.value !== id) return;
  api("/api/admin/members/logins?user_id=" + id).then((data) => {
    loginView.value = { ...loginView.value, [id]: data.items || [] };
  }).catch((e) => {
    loginView.value = { ...loginView.value, [id]: [] };
    err.value = e.message || "请求失败";
  });
}

function fightSlice(id) {
  const pairs = ((fightView.value[id] || {}).pairs) || [];
  const pages = Math.max(1, Math.ceil(pairs.length / 10));
  const page = Math.min(Math.max(1, fightPage.value[id] || 1), pages);
  const start = (page - 1) * 10;
  return { rows: pairs.slice(start, start + 10), page, pages, total: pairs.length };
}

function setFightPage(id, page) {
  fightPage.value = { ...fightPage.value, [id]: page };
}

async function toggleFight(m) {
  if (openFight.value === m.id) {
    openFight.value = 0;
    return;
  }
  openFight.value = m.id;
  fightBusy.value = m.id;
  fightErr.value = { ...fightErr.value, [m.id]: "" };
  try {
    const data = await api("/api/admin/members/wargame?user_id=" + m.id);
    fightView.value = { ...fightView.value, [m.id]: data };
  } catch (e) {
    fightErr.value = { ...fightErr.value, [m.id]: e.message };
  } finally {
    if (fightBusy.value === m.id) fightBusy.value = 0;
  }
}

function toggleTier(m) {
  if (openTier.value === m.id) {
    openTier.value = 0;
    return;
  }
  openTier.value = m.id;
  tierDraft.value = { ...tierDraft.value, [m.id]: m.tier || "初级" };
}

async function saveDeskTest(m, on, event) {
  if (deskBusy.value) return;
  err.value = "";
  deskBusy.value = m.id;
  try {
    const data = await api("/api/admin/members/desk-test", { user_id: m.id, on: !!on });
    paintMembers(data.members);
  } catch (e) {
    err.value = e.message || "请求失败";
    if (event && event.target) event.target.checked = !!m.desk_test;
  } finally {
    deskBusy.value = 0;
  }
}

async function saveTier(m) {
  if (tierBusy.value) return;
  const tier = String(tierDraft.value[m.id] || "").trim();
  tierErr.value = { ...tierErr.value, [m.id]: "" };
  if (!TIERS.includes(tier)) {
    tierErr.value = { ...tierErr.value, [m.id]: "请选一个会员等级" };
    return;
  }
  err.value = "";
  tierBusy.value = m.id;
  try {
    const data = await api("/api/admin/members/tier", { user_id: m.id, tier });
    paintMembers(data.members);
    tierNote.value = { ...tierNote.value, [m.id]: "会员等级已改成 " + tier };
  } catch (e) {
    const message = e.message || "请求失败";
    err.value = message;
    tierErr.value = { ...tierErr.value, [m.id]: message };
  } finally {
    tierBusy.value = 0;
  }
}

function togglePwd(m) {
  if (openPwd.value === m.id) {
    openPwd.value = 0;
    return;
  }
  openPwd.value = m.id;
  pwdErr.value = { ...pwdErr.value, [m.id]: "" };
}

async function saveMemberPassword(m) {
  if (pwdBusy.value) return;
  const password = String(pwdDraft.value[m.id] || "");
  pwdErr.value = { ...pwdErr.value, [m.id]: "" };
  pwdNote.value = { ...pwdNote.value, [m.id]: "" };
  if (password.length < 6 || password.length > 72) {
    pwdErr.value = { ...pwdErr.value, [m.id]: "密码至少 6 位" };
    return;
  }
  if (!window.confirm("把 " + m.username + " 的登录密码改掉？这个账号已有的登录会退出，之后用新密码登录。")) return;
  err.value = "";
  pwdBusy.value = m.id;
  try {
    const data = await api("/api/admin/members/password", { user_id: m.id, password });
    paintMembers(data.members);
    pwdDraft.value = { ...pwdDraft.value, [m.id]: "" };
    pwdNote.value = { ...pwdNote.value, [m.id]: "密码已改，请用新密码登录" };
  } catch (e) {
    const message = e.message || "请求失败";
    err.value = message;
    pwdErr.value = { ...pwdErr.value, [m.id]: message };
  } finally {
    pwdBusy.value = 0;
  }
}

function toggleExpiry(m) {
  if (openExpiry.value === m.id) {
    openExpiry.value = 0;
    return;
  }
  openExpiry.value = m.id;
  const day = expiryDay(m.expires_at);
  if (!expiryDraft.value[m.id] && day) {
    expiryDraft.value = { ...expiryDraft.value, [m.id]: day };
  }
}

async function saveExpiry(m, action) {
  if (expiryBusy.value) return;
  if (action === "expire") {
    if (!window.confirm("把 " + m.username + " 设为已过期？有效期会改成北京时间的昨天。未勾选「显示过期」时，这个账号会从列表里消失。")) return;
  }
  if (action === "month" && !String(m.expires_at || "").trim()) {
    if (!window.confirm(m.username + " 现在不限期。延长一个月会从今天起算，改成一个月后到期。")) return;
  }
  err.value = "";
  expiryErr.value = { ...expiryErr.value, [m.id]: "" };
  const body = { user_id: m.id, action };
  if (action === "custom") {
    body.expires_at = String(expiryDraft.value[m.id] || "").trim();
    if (!body.expires_at) {
      expiryErr.value = { ...expiryErr.value, [m.id]: "请选一个日期" };
      return;
    }
  }
  expiryBusy.value = m.id;
  try {
    const data = await api("/api/admin/members/expiry", body);
    paintMembers(data.members);
    const saved = (data.members || []).find((row) => row.id === m.id);
    const day = saved && saved.expires_at ? String(saved.expires_at).slice(0, 10) : "";
    expiryNote.value = {
      ...expiryNote.value,
      [m.id]: action === "expire" ? "已设为过期" : "有效期已改到 " + (day || "不限期"),
    };
    if (day) expiryDraft.value = { ...expiryDraft.value, [m.id]: day };
  } catch (e) {
    const message = e.message || "请求失败";
    err.value = message;
    expiryErr.value = { ...expiryErr.value, [m.id]: message };
  } finally {
    expiryBusy.value = 0;
  }
}

async function createMember() {
  if (creating.value) return;
  createErr.value = "";
  createNote.value = "";
  memberErr.value = "";
  err.value = "";
  creating.value = true;
  try {
    const data = await api("/api/admin/members/create", {
      username: newName.value.trim(),
      password: newPassword.value,
      tier: newTier.value,
      expires_at: newExpiry.value,
    });
    paintMembers(data.members);
    createNote.value = "已创建 " + newName.value.trim();
    newName.value = "";
    newPassword.value = "";
  } catch (e) {
    const message = e.message || "请求失败";
    createErr.value = message;
    err.value = message;
  } finally {
    creating.value = false;
  }
}

async function deleteMember(m) {
  if (deleting.value) return;
  memberErr.value = "";
  if (me.value && m.id === me.value.id) {
    memberErr.value = "当前登录的这个管理员留着，换别的管理员再删";
    return;
  }
  const bits = ["删除登录账号 " + m.username + "？"];
  if (m.admin) bits.push("这是管理员。");
  if (onlineOf(m)) bits.push("这个账号正在线上。");
  bits.push("订单、订阅和登录会一起删掉。");
  if (!window.confirm(bits.join(""))) return;
  err.value = "";
  deleting.value = m.id;
  try {
    const data = await api("/api/admin/members/delete", { user_id: m.id });
    paintMembers(data.members);
    if (openMember.value === m.id) openMember.value = 0;
    if (openTier.value === m.id) openTier.value = 0;
    if (openExpiry.value === m.id) openExpiry.value = 0;
    if (openPwd.value === m.id) openPwd.value = 0;
    if (openFight.value === m.id) openFight.value = 0;
  } finally {
    deleting.value = 0;
  }
}

async function clearMember(m) {
  if (clearing.value) return;
  if (!window.confirm("清空 " + m.username + " 的账号配置？档位、有效期、管理、指挥测试、攻打 QQ 和超级强攻拒绝上限会留下。")) return;
  err.value = "";
  clearing.value = m.id;
  try {
    const data = await api("/api/admin/members/clear", { user_id: m.id });
    paintMembers(data.members);
  } finally {
    clearing.value = 0;
  }
}

async function loadAdmin() {
  const jobs = await Promise.allSettled([loadCities(), loadMembers(), loadScan(), refreshFighters(), loadFeature()]);
  const failed = jobs.find((job) => job.status === "rejected");
  if (failed) err.value = failed.reason.message || "有一块没加载出来";
}

async function enter() {
  err.value = "";
  await api("/api/login", { username: username.value, password: password.value });
  await loadMe();
}

async function loadMe() {
  const r = await fetch("/api/me", { credentials: "same-origin" });
  if (!r.ok) return;
  const who = await r.json();
  me.value = who.user;
  if (!who.user.admin) return;
  await loadAdmin();
}

function stopScanTimer() {
  if (!scanTimer) return;
  clearInterval(scanTimer);
  scanTimer = 0;
}

async function refreshScanLogin() {
  const data = await api("/api/admin/scan-login");
  scanLogin.value = data;
  scanErr.value = "";
  if (data.qr && data.qr_at) {
    const next = "/api/admin/scan-qr?t=" + encodeURIComponent(data.qr_at);
    if (scanQr.value.split("&r=")[0] !== next) scanQr.value = next;
  } else scanQr.value = "";
}

function watchScan(on) {
  stopScanTimer();
  if (!on) return;
  refreshScanLogin().catch((e) => (scanErr.value = e.message));
  scanTimer = setInterval(() => {
    refreshScanLogin().catch((e) => (scanErr.value = e.message));
  }, 2000);
}

async function logout() {
  await api("/api/logout", {});
  me.value = null;
  members.value = [];
  openMember.value = 0;
  openExpiry.value = 0;
  openTier.value = 0;
  openPwd.value = 0;
  openFight.value = 0;
  fighters.value = [];
  scanRanges.value = [];
  clearMemberFilters();
  clearFighterFilters();
  sheet.value = "members";
  scanLogin.value = null;
  scanQr.value = "";
  scanErr.value = "";
  stopScanTimer();
  memberPage.value = 1;
  fighterPage.value = 1;
}

watch(sheet, (value) => {
  watchScan(value === "scan" && !!(me.value && me.value.admin));
});

onMounted(async () => {
  await loadMe();
  fighterTimer = setInterval(() => {
    if (me.value && me.value.admin) refreshFighters().catch(() => {});
  }, 5000);
});
onUnmounted(() => {
  clearInterval(fighterTimer);
  stopScanTimer();
});
</script>

<template>
  <Teleport to="body">
    <HiddenMark v-if="me" :text="me.username" />
  </Teleport>
  <main :class="{ 'admin-log': !!logQq, 'admin-desk': sheet === 'desk' }">
    <h1>管理</h1>
    <p class="lead" v-if="!me">
      管理员登录后，在这里查看成员配置、安排扫描，并查看每个攻打 QQ 的状态。
      <a class="ghost" href="/">回到订阅</a>
    </p>
    <form v-if="!me" @submit.prevent="enter().catch((e) => (err = e.message))">
      <label>用户名<input v-model="username" autocomplete="username" required /></label>
      <label>密码<input v-model="password" type="password" autocomplete="current-password" required /></label>
      <button type="submit">登录</button>
    </form>
    <template v-else-if="!me.admin">
      <p class="lead">
        {{ me.username }} 没有管理权限。
        <a class="ghost" href="/">回到订阅</a>
        <button type="button" class="ghost" @click="logout">退出</button>
      </p>
    </template>
    <template v-else>
      <p class="lead">
        {{ me.username }}
        <a class="ghost" href="/pwd-lab">密码登录测试</a>
        <a class="ghost" href="/api/test">攻打号 NapCat 测试</a>
        <a class="ghost" href="/">回到订阅</a>
        <button type="button" class="ghost" @click="logout">退出</button>
      </p>
      <div class="sheet-switch" role="tablist" aria-label="账号表">
        <button type="button" role="tab" :aria-selected="sheet === 'members'" :class="{ ghost: sheet !== 'members' }" @click="sheet = 'members'">成员账号</button>
        <button type="button" role="tab" :aria-selected="sheet === 'fighters'" :class="{ ghost: sheet !== 'fighters' }" @click="sheet = 'fighters'">攻打 QQ</button>
        <button type="button" role="tab" :aria-selected="sheet === 'scan'" :class="{ ghost: sheet !== 'scan' }" @click="sheet = 'scan'">扫描号</button>
        <button type="button" role="tab" :aria-selected="sheet === 'feature'" :class="{ ghost: sheet !== 'feature' }" @click="sheet = 'feature'">新功能</button>
        <button type="button" role="tab" :aria-selected="sheet === 'desk'" :class="{ ghost: sheet !== 'desk' }" @click="sheet = 'desk'">指挥测试</button>
      </div>
      <template v-if="sheet === 'members'">
      <p class="muted">看每个登录账号自己改过的配置。清空后回到默认，档位、有效期、管理、指挥测试、攻打 QQ 和超级强攻拒绝上限不动。点「会员等级」可以改成初级、中级、高级、高级pro 或监控。监控不绑定攻打 QQ，进来可以查敌人页码和监控敌人。点「有效期」可以设为过期、延长一个月，或改成指定日期。点「改密码」给忘记密码的成员设一个新密码，这个账号已有的登录会退出，之后用新密码登录。过期账号默认不显示，有效期当天仍然有效，没填有效期的一直显示。每页 20 个，点表头可以排序。创建账号不带管理权限，有效期留空就是不限期。删除会连订单、订阅和登录一起去掉，当前登录的管理员不能删自己。</p>
      <form class="filters" @submit.prevent="createMember()">
        <label>用户名<input v-model="newName" autocomplete="off" required /></label>
        <label>密码<input v-model="newPassword" type="password" autocomplete="new-password" required /></label>
        <label>会员等级
          <select v-model="newTier">
            <option v-for="t in TIERS" :key="'new' + t">{{ t }}</option>
          </select>
        </label>
        <label>有效期<input v-model="newExpiry" type="date" title="留空就是不限期" /></label>
        <button type="submit" :disabled="creating">创建账号</button>
      </form>
      <p v-if="createErr" class="err">{{ createErr }}</p>
      <p v-else-if="createNote" class="muted">{{ createNote }}</p>
      <form class="filters" @submit.prevent>
        <label>搜索<input v-model="memberQ" placeholder="账号或 QQ" /></label>
        <label>区服
          <select v-model="memberRegion">
            <option value="">全部</option>
            <option value="0">未识别</option>
            <option v-for="r in regionOptions" :key="'mr' + r" :value="String(r)">{{ r }}区</option>
          </select>
        </label>
        <label>状态
          <select v-model="memberOnline">
            <option value="">全部</option>
            <option value="on">在线</option>
            <option value="off">没在跑</option>
          </select>
        </label>
        <label>档
          <select v-model="memberTier">
            <option value="">全部</option>
            <option v-for="t in TIERS" :key="'ft' + t">{{ t }}</option>
          </select>
        </label>
        <label>绑定
          <select v-model="memberBind">
            <option value="">全部</option>
            <option value="hide">不看未绑定</option>
            <option value="only">只看未绑定</option>
          </select>
        </label>
        <label class="choice" title="有效期按北京时间。到期当天仍显示，没填有效期的一直显示。">
          <input type="checkbox" v-model="showExpired" />
          显示过期
        </label>
        <button v-if="memberFilterOn" type="button" class="ghost" @click="clearMemberFilters">清除筛选</button>
      </form>
      <p v-if="memberErr" class="err">{{ memberErr }}</p>
      <p class="muted pager" v-if="members.length">
        显示 {{ memberView.from }}–{{ memberView.to }} / {{ shownMembers.length }} 个<template v-if="shownMembers.length !== members.length">，共 {{ members.length }} 个</template><template v-if="hiddenExpiredMembers">，已隐藏 {{ hiddenExpiredMembers }} 个过期</template>
        <template v-if="memberView.pages > 1">
          <button type="button" class="ghost" :disabled="memberView.page <= 1" @click="memberPage = memberView.page - 1">上一页</button>
          第 {{ memberView.page }} / {{ memberView.pages }} 页
          <button type="button" class="ghost" :disabled="memberView.page >= memberView.pages" @click="memberPage = memberView.page + 1">下一页</button>
        </template>
      </p>
      <div class="wide" v-if="memberView.rows.length">
        <table class="members">
          <thead>
            <tr>
              <th><button type="button" class="sort" :class="{ on: memberSort === 'username' }" title="点击排序" @click="toggleSort('m', 'username')">登录账号{{ sortHint('username', memberSort, memberDir) }}</button></th>
              <th><button type="button" class="sort" :class="{ on: memberSort === 'tier' }" title="点击排序" @click="toggleSort('m', 'tier')">档{{ sortHint('tier', memberSort, memberDir) }}</button></th>
              <th><button type="button" class="sort" :class="{ on: memberSort === 'expires' }" title="点击排序" @click="toggleSort('m', 'expires')">有效期{{ sortHint('expires', memberSort, memberDir) }}</button></th>
              <th><button type="button" class="sort" :class="{ on: memberSort === 'qq' }" title="点击排序" @click="toggleSort('m', 'qq')">攻打 QQ{{ sortHint('qq', memberSort, memberDir) }}</button></th>
              <th><button type="button" class="sort" :class="{ on: memberSort === 'region' }" title="点击排序" @click="toggleSort('m', 'region')">区服{{ sortHint('region', memberSort, memberDir) }}</button></th>
              <th><button type="button" class="sort" :class="{ on: memberSort === 'online' }" title="点击排序" @click="toggleSort('m', 'online')">状态{{ sortHint('online', memberSort, memberDir) }}</button></th>
              <th></th>
            </tr>
          </thead>
          <tbody>
            <template v-for="m in memberView.rows" :key="m.id">
              <tr>
                <td>{{ m.username }}<span v-if="m.admin" class="muted"> · 管理</span><span v-if="m.desk_test" class="muted"> · 测试</span></td>
                <td>{{ m.tier || "初级" }}</td>
                <td>{{ m.expires_at || "不限期" }}<span v-if="memberExpired(m)" class="off"> 已过期</span></td>
                <td>{{ m.attack_qq || "—" }}</td>
                <td>{{ regionText(m) }}</td>
                <td :class="onlineOf(m) ? 'on' : 'off'">{{ onlineOf(m) ? "在线" : "没在跑" }}</td>
                <td class="member-ops">
                  <button type="button" class="ghost" @click="toggleMember(m.id)">{{ openMember === m.id ? "收起" : "配置" }}</button>
                  <button type="button" class="ghost" :class="{ here: openFight === m.id }" :aria-expanded="openFight === m.id" @click="toggleFight(m).catch((e) => (err = e.message))">{{ openFight === m.id ? "收起" : "对战" }}</button>
                  <button type="button" class="ghost" :disabled="clearing === m.id" @click="clearMember(m).catch((e) => (err = e.message))">清空</button>
                  <button type="button" class="ghost" :class="{ here: openTier === m.id }" :aria-expanded="openTier === m.id" @click="toggleTier(m)">{{ openTier === m.id ? "收起" : "会员等级" }}</button>
                  <button type="button" class="ghost" :class="{ here: openExpiry === m.id }" :aria-expanded="openExpiry === m.id" @click="toggleExpiry(m)">{{ openExpiry === m.id ? "收起" : "有效期" }}</button>
                  <button type="button" class="ghost" :class="{ here: openPwd === m.id }" :aria-expanded="openPwd === m.id" @click="togglePwd(m)">{{ openPwd === m.id ? "收起" : "改密码" }}</button>
                  <button type="button" class="ghost" :disabled="deleting === m.id" @click="deleteMember(m).catch((e) => (err = e.message))">删除</button>
                </td>
              </tr>
              <tr v-if="openTier === m.id">
                <td colspan="7" class="member-cfg member-expiry">
                  <p>当前：{{ m.tier || "初级" }}。中级起可以远程扫码攻打。高级再加上自动索敌、自动锁敌和清城高级配置。高级pro再加上活动助手和基地战。公会战役从初级就能用。监控不绑定攻打 QQ，进来可以查敌人页码和监控敌人。</p>
                  <form class="expiry-actions" @submit.prevent="saveTier(m)">
                    <label>会员等级
                      <select v-model="tierDraft[m.id]">
                        <option v-for="t in TIERS" :key="m.id + t" :value="t">{{ t }}</option>
                      </select>
                    </label>
                    <button type="submit" :disabled="tierBusy === m.id">保存</button>
                  </form>
                  <p v-if="tierErr[m.id]" class="err">{{ tierErr[m.id] }}</p>
                  <p v-else-if="tierNote[m.id]" class="muted">{{ tierNote[m.id] }}</p>
                </td>
              </tr>
              <tr v-if="openPwd === m.id">
                <td colspan="7" class="member-cfg member-expiry">
                  <p>给 {{ m.username }} 设一个新密码。至少 6 位。保存后这个账号已有的登录会退出，再用新密码登录。</p>
                  <form class="expiry-actions" @submit.prevent="saveMemberPassword(m)">
                    <label>新密码
                      <input v-model="pwdDraft[m.id]" type="password" autocomplete="new-password" required />
                    </label>
                    <button type="submit" :disabled="pwdBusy === m.id">保存</button>
                  </form>
                  <p v-if="pwdErr[m.id]" class="err">{{ pwdErr[m.id] }}</p>
                  <p v-else-if="pwdNote[m.id]" class="muted">{{ pwdNote[m.id] }}</p>
                </td>
              </tr>
              <tr v-if="openExpiry === m.id">
                <td colspan="7" class="member-cfg member-expiry">
                  <p>当前：{{ m.expires_at || "不限期" }}<span v-if="memberExpired(m)">，已过期</span>。按北京时间，到期当天仍然有效。</p>
                  <div class="expiry-actions">
                    <button type="button" :disabled="expiryBusy === m.id" @click="saveExpiry(m, 'expire').catch((e) => (err = e.message))">设为过期</button>
                    <button type="button" :disabled="expiryBusy === m.id" @click="saveExpiry(m, 'month').catch((e) => (err = e.message))">延长一个月</button>
                    <form @submit.prevent="saveExpiry(m, 'custom').catch((e) => (err = e.message))">
                      <label>自定义
                        <input type="date" v-model="expiryDraft[m.id]" />
                      </label>
                      <button type="submit" :disabled="expiryBusy === m.id">保存</button>
                    </form>
                  </div>
                  <p v-if="expiryErr[m.id]" class="err">{{ expiryErr[m.id] }}</p>
                  <p v-else-if="expiryNote[m.id]" class="muted">{{ expiryNote[m.id] }}</p>
                </td>
              </tr>
              <tr v-if="openFight === m.id">
                <td colspan="7" class="member-cfg">
                  <div class="member-fight-body">
                  <p v-if="fightBusy === m.id" class="muted">读取中</p>
                  <p v-else-if="fightErr[m.id]" class="err">{{ fightErr[m.id] }}</p>
                  <template v-else-if="fightView[m.id]">
                    <p class="muted">{{ fightView[m.id].username }} 的军事演习。同一对保留最近 10 场简易战报。最近一场留下将领和参谋，点深度解析看。时间是北京时间。</p>
                    <p v-if="fightView[m.id].note" class="muted">{{ fightView[m.id].note }}</p>
                    <template v-for="pair in fightSlice(m.id).rows" :key="pair.uid">
                      <p class="wg-saved">{{ pair.name || pair.uid }}</p>
                      <template v-for="fight in pair.fights" :key="pair.uid + '-' + fight.id + '-' + fight.at">
                        <p class="muted">{{ fight.at }}</p>
                        <BattleReport :battle="fight.battle" />
                      </template>
                    </template>
                    <p v-if="fightSlice(m.id).pages > 1" class="muted pager">
                      <button type="button" class="ghost" :disabled="fightSlice(m.id).page <= 1" @click="setFightPage(m.id, fightSlice(m.id).page - 1)">上一页</button>
                      第 {{ fightSlice(m.id).page }} / {{ fightSlice(m.id).pages }} 页，共 {{ fightSlice(m.id).total }} 对
                      <button type="button" class="ghost" :disabled="fightSlice(m.id).page >= fightSlice(m.id).pages" @click="setFightPage(m.id, fightSlice(m.id).page + 1)">下一页</button>
                    </p>
                  </template>
                  </div>
                </td>
              </tr>
              <tr v-if="openMember === m.id">
                <td colspan="7" class="member-cfg">
                  <label class="choice">
                    <input type="checkbox" :checked="!!m.desk_test" :disabled="deskBusy === m.id" @change="saveDeskTest(m, $event.target.checked, $event)" />
                    参与指挥测试
                  </label>
                  <p class="muted">勾上之后，这个号在自己的页面能看到编队，可以接受邀请或退出。没勾的号看不到，也不能操作。</p>
                  <p>最近登录</p>
                  <p class="muted">记下登录时服务器看到的 IP、浏览器，以及这个浏览器自己的标记。网页拿不到网卡 MAC。同一个人换网络，IP 会变；同一个网络里的人，IP 可能一样。标记一样，就是同一个浏览器。</p>
                  <p v-if="!loginView[m.id]" class="muted">读取中</p>
                  <p v-else-if="!loginView[m.id].length" class="muted">还没有登录记录。</p>
                  <p v-for="(row, i) in loginView[m.id] || []" :key="m.id + '-login-' + i">{{ row.at }} · {{ row.ip }} · {{ row.browser }} · 标记 {{ row.device }}</p>
                  <p>订阅 QQ：{{ m.qq_target || "—" }}</p>
                  <p>挂机：{{ m.hold_all ? "全天候" : "关" }}</p>
                  <p>定时关闭：{{ m.off_at || "未设" }}</p>
                  <p>自动锁敌：{{ m.auto_lock ? "开" : "关" }} · 锁敌恢复卡 {{ m.lock_cards }} 张/小时</p>
                  <p>恢复卡上限：{{ m.card_max }} · 摩多：{{ m.modo_cards || 0 }}</p>
                  <p>城外补士气：{{ m.away_morale ? "士气低于 " + m.away_morale : "不补" }}</p>
                  <p>行动力恢复卡：士气高于 {{ m.ap_card_line ?? 500 }} 优先用</p>
                  <p>打完后退：{{ retreatText(m.retreat_mode, m.retreat_hops, m.retreat_city, m.retreat_fail) }}</p>
                  <p>清城扫页：{{ clearPages(m) }} · 一次 10 页 · 空城再打 {{ m.clear_wait ? m.clear_wait + " 分钟" : "结束" }}</p>
                  <p>清城后退：{{ retreatText(m.clear_retreat_mode, m.clear_retreat_hops, m.clear_retreat_city, m.clear_retreat_fail) }}</p>
                  <p>优先类型：{{ prioTypeText(m) }}</p>
                  <p>专门打官员：{{ m.clear_officer_only ? "开" : "关" }}</p>
                  <p>优先 UID：{{ prioText(m) }}</p>
                  <p>日常定时：{{ m.daily_at || "未设" }}</p>
                  <p>刷摩多定时：{{ m.modo_at || "未设" }} · 恢复卡 {{ m.modo_cards || 0 }}</p>
                  <p>
                    超级强攻：今日已拒绝 {{ m.storm_used || 0 }} 次
                    <template v-if="!(Number(m.storm_cap) > 0)">· 不拒绝</template>
                    <template v-else>· 上限 {{ m.storm_cap }} 次<template v-if="(m.storm_used || 0) >= m.storm_cap">，已停</template></template>
                  </p>
                  <label class="choice">
                    <input type="checkbox" :checked="!!m.watch_on" @change="saveWatch(m, $event)" />
                    监控敌人
                  </label>
                  <p class="muted">默认关。管理员始终可用。勾上后这个账号也能看到并使用监控敌人，仍然要绑定攻打 QQ。查页码不在这里开，把会员等级改成监控。</p>
                  <label class="choice">
                    <input type="checkbox" :checked="!!m.soul_token_on" @change="saveSoulToken(m, $event)" />
                    军魂领悟令
                  </label>
                  <p class="muted">默认关。管理员始终可用。勾上后这个账号也能在活动助手里看到并购买军魂领悟令。</p>
                  <form class="storm-cap" @submit.prevent="saveStormCap(m)">
                    <label>每日上限
                      <input v-model="m.storm_cap_text" inputmode="numeric" placeholder="不拒绝" />
                    </label>
                    <button type="submit">保存</button>
                    <span v-if="stormErr[m.id]" class="err">{{ stormErr[m.id] }}</span>
                    <span v-else class="muted">{{ stormNotes[m.id] }}</span>
                  </form>
                  <p class="muted">登录账号默认不拒绝。留空或填 0 都不自动拒绝；填 0 时，这个登录账号绑定的攻打 QQ 一律不拒绝。只有这里填了大于 0 的次数才会拒绝，按北京时间每天 0 点重新计算。成功发出拒绝才算一次，达到上限后这个登录账号今天不再自动拒绝。</p>
                </td>
              </tr>
            </template>
          </tbody>
        </table>
      </div>
      <p v-if="!members.length" class="muted">还没有登录账号。</p>
      <p v-else-if="!shownMembers.length" class="muted">{{ hiddenExpiredMembers && !memberFilterOn ? "过期账号已隐藏。" : "没有符合筛选的账号。" }}</p>
      </template>
      <template v-else-if="sheet === 'scan'">
        <h2>扫描号</h2>
        <p class="muted">每个扫描号一条。进程还在时显示在线、登录中或正在等扫码。进程停了显示掉线。收到超级强攻就在这条连接上拒绝，今天拒绝了几次写在强攻这一列。</p>
        <div class="wide" v-if="scanLogin && (scanLogin.accounts || []).length">
          <table class="fighters">
            <thead>
              <tr>
                <th>扫描 QQ</th>
                <th>状态</th>
                <th>强攻</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="(a, i) in scanLogin.accounts" :key="(a.qq || 'scan') + i">
                <td>{{ a.qq || "—" }}</td>
                <td :class="a.online ? 'on' : 'off'">{{ a.detail }}</td>
                <td>今日已拒绝 {{ a.storm_used || 0 }} 次</td>
              </tr>
            </tbody>
          </table>
        </div>
        <h2>扫描号登录</h2>
        <p class="muted">只显示扫描进程正在等的那一张。用扫描号的手机 QQ 对着屏幕扫，不要把图存进同一部手机的相册再扫。大约两分钟过期，过期后进程会换一张，这里跟着换。</p>
        <p v-if="scanErr" class="err">{{ scanErr }}</p>
        <p v-else-if="!scanLogin" class="muted">正在看扫描号的登录状态。</p>
        <template v-else>
          <p>{{ scanLogin.detail }}</p>
          <p v-if="scanLogin.at" class="muted">{{ scanLogin.at }}</p>
          <img v-if="scanQr" class="qr scan-qr" :src="scanQr" alt="扫描号登录二维码" />
        </template>
        <h2>扫描安排</h2>
        <form class="stack scan-form" @submit.prevent="saveScan().catch((e) => (err = e.message))">
          <label>间隔秒<input v-model="scanGap" inputmode="numeric" required /></label>
          <label>停扫开始<input v-model="quietStart" type="time" /></label>
          <label>停扫结束<input v-model="quietEnd" type="time" /></label>
          <p class="muted">北京时间。例如 01:00 到 05:00 这段不翻页，游戏连接保持。23:00 到 05:00 这样跨过零点也可以。两个都空着就是全天扫。页码从 0 起，含结束页；订阅页面上的页数要减 1。一座城可以写多段，用分号隔开，例如 0-10; 20-30; 200-230。挨着或重叠的段会并成一段。</p>
          <p v-if="scanQuiet">现在处于停扫时段，扫描会跳过。</p>
          <table class="scan">
            <thead>
              <tr><th>城市</th><th>页码段</th><th></th></tr>
            </thead>
            <tbody>
              <tr v-for="(row, i) in scanRanges" :key="i">
                <td>
                  <select v-model="row.city_id" required>
                    <option value="" disabled>选择城市</option>
                    <option v-if="row.city_id && !cities.some((c) => String(c.id) === String(row.city_id))" :value="String(row.city_id)">{{ row.city_name || row.city_id }}</option>
                    <option v-for="c in cities" :key="c.id" :value="String(c.id)">{{ cityLabel(c) }}</option>
                  </select>
                </td>
                <td><input v-model="row.pages" class="pages" required placeholder="0-10; 20-30; 200-230" /></td>
                <td><button type="button" class="ghost" @click="scanRanges.splice(i, 1)">去掉</button></td>
              </tr>
            </tbody>
          </table>
          <p v-if="!scanRanges.length" class="muted">还没有城市。加上之后，扫描进程按这里的页范围翻。</p>
          <p>
            <button type="button" class="ghost" @click="addScanCity">加一座城</button>
            <button type="submit">保存扫描安排</button>
            <span class="muted">{{ scanNote }}</span>
          </p>
        </form>
      </template>
      <template v-else-if="sheet === 'feature'">
        <h2>新功能</h2>
        <p class="muted">这里是唯一的新功能推送，军事演习说明也在这条里改。说明用 Markdown，右侧是预览。图片地址单独一行就会显示成图片，也可以写成 ![](地址)。选定会员等级，再点推送。只给这一档看，不包含更高或更低的档。点「确认」之后记在这个登录账号上。再推一次，看过的人也会再看到。</p>
        <form class="stack feature-form" @submit.prevent="saveFeature()">
          <label>标题<input v-model="featureTitle" maxlength="80" /></label>
          <label>会员等级
            <select v-model="featureTier">
              <option v-for="t in TIERS" :key="'feature' + t">{{ t }}</option>
            </select>
          </label>
          <div class="feature-field">
            <span>说明</span>
            <MarkdownDoc v-model="featureText" />
          </div>
          <p>
            <button type="submit" :disabled="featureBusy">保存</button>
            <button type="button" :disabled="featureBusy" @click="pushFeature()">推送给成员</button>
            <span class="muted">{{ featureNote }}</span>
          </p>
        </form>
        <p v-if="featureErr" class="err">{{ featureErr }}</p>
        <p v-if="featurePushId" class="muted">上次推送 {{ featurePushedAt }}。</p>
        <p v-else class="muted">还没有推送给成员。</p>
        <form class="stack" @submit.prevent>
          <label>图片
            <input type="file" accept="image/png,image/jpeg,image/gif,image/webp" :disabled="featureBusy" @change="addFeatureImage" />
          </label>
        </form>
        <div class="feature-imgs" v-if="featureImages.length">
          <figure v-for="img in featureImages" :key="img.name">
            <img :src="img.url" alt="" />
            <button type="button" class="ghost" :disabled="featureBusy" @click="dropFeatureImage(img.name)">去掉</button>
          </figure>
        </div>
        <p v-else class="muted">还没有图片。png、jpg、gif、webp 都可以，最多 6 张。</p>
      </template>
      <template v-else-if="sheet === 'desk'">
        <DeskPage />
      </template>
      <template v-else-if="logQq">
        <div class="qq-log-head">
          <button type="button" class="ghost" @click="closeQqLog">返回攻打 QQ</button>
          <h2>攻打 QQ {{ logQq }}</h2>
          <button type="button" class="ghost" :disabled="logBusy" @click="loadQqLog">{{ logBusy ? "正在读" : "刷新" }}</button>
        </div>
        <div class="qq-days" role="tablist" aria-label="日志范围">
          <button type="button" class="ghost" :class="{ here: logDays === '1' }" @click="pickLogDays('1')">今天</button>
          <button type="button" class="ghost" :class="{ here: logDays === '3' }" @click="pickLogDays('3')">近 3 天</button>
          <button type="button" class="ghost" :class="{ here: logDays === '7' }" @click="pickLogDays('7')">近 7 天</button>
        </div>
        <p v-if="logErr" class="err">{{ logErr }}</p>
        <p v-else-if="logBusy && !logView" class="muted">正在读日志。</p>
        <template v-if="logView">
          <p>登录账号：{{ accountLine(logView.accounts) }}</p>
          <p class="muted">留空 UID 的是清城。同一条过了分钟再排队，就是空城再打。打完、空了、还有打不过的人，都按这个分钟再来。城里没人时人留在原地。人已经在要退到的城里就不再移动。当前说明写在订单上，每一次再打写在运行日志里。空城再打：{{ clearWaitLine(logView.accounts) }}。</p>
          <h3>提交的攻打</h3>
          <div class="wide qq-orders" v-if="logView.orders.length">
            <table>
              <thead>
                <tr>
                  <th>提交</th>
                  <th>登录账号</th>
                  <th>类型</th>
                  <th>城市</th>
                  <th>对象</th>
                  <th>状态</th>
                  <th>打中</th>
                  <th>说明</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="it in logView.orders" :key="it.id">
                  <td>{{ it.created_at || "—" }}</td>
                  <td>{{ it.username || "—" }}</td>
                  <td>{{ it.label }}</td>
                  <td>{{ orderWhere(it) }}</td>
                  <td>{{ orderWho(it) }}</td>
                  <td>{{ orderStatus(it.status) }}<template v-if="it.run_at"> · {{ it.run_at }}</template></td>
                  <td>{{ beatText(it) }}</td>
                  <td class="reason">{{ it.reason || "—" }}</td>
                </tr>
              </tbody>
            </table>
          </div>
          <p v-else class="muted">还没有提交过攻打。</p>
          <h3>运行日志</h3>
          <p v-if="logView.lines_cut" class="muted">行数比较多，这里只留最近的一部分。</p>
          <pre v-if="logView.lines.length" class="qq-log">{{ logView.lines.join("\n") }}</pre>
          <p v-else class="muted">这几天的运行日志里没有对得上的行。</p>
          <h3>任务日志</h3>
          <p v-if="!(logView.tasks || []).length" class="muted">没有按任务分开的日志。</p>
          <details v-for="task in logView.tasks" :key="task.name" class="qq-task-file" open>
            <summary>{{ task.name }}<span v-if="task.cut" class="muted"> · 只留末尾</span></summary>
            <pre v-if="task.lines.length" class="qq-task">{{ task.lines.join("\n") }}</pre>
            <p v-else class="muted">这个任务这几天没有新行。</p>
          </details>
        </template>
      </template>
      <template v-else>
      <p class="muted">每 5 秒刷新。每个攻打 QQ 一条线程，票据在对应的 cookie 文件里。登录账号过期后，这条默认也不显示。每页 20 个，点表头可以排序。点「日志」看这个号提交的攻打和对应日志。</p>
      <form class="filters" @submit.prevent>
        <label>搜索<input v-model="fighterQ" placeholder="账号或 QQ" /></label>
        <label>区服
          <select v-model="fighterRegion">
            <option value="">全部</option>
            <option value="0">未识别</option>
            <option v-for="r in regionOptions" :key="'fr' + r" :value="String(r)">{{ r }}区</option>
          </select>
        </label>
        <label>状态
          <select v-model="fighterOnline">
            <option value="">全部</option>
            <option value="on">在线</option>
            <option value="off">没在跑</option>
          </select>
        </label>
        <label class="choice" title="跟成员账号用同一个开关。登录账号过期后，这条攻打 QQ 默认不显示。">
          <input type="checkbox" v-model="showExpired" />
          显示过期
        </label>
        <button v-if="fighterFilterOn" type="button" class="ghost" @click="clearFighterFilters">清除筛选</button>
      </form>
      <p class="muted pager" v-if="fighters.length">
        显示 {{ fighterView.from }}–{{ fighterView.to }} / {{ shownFighters.length }} 个<template v-if="shownFighters.length !== fighters.length">，共 {{ fighters.length }} 个</template><template v-if="hiddenExpiredFighters">，已隐藏 {{ hiddenExpiredFighters }} 个过期</template>
        <template v-if="fighterView.pages > 1">
          <button type="button" class="ghost" :disabled="fighterView.page <= 1" @click="fighterPage = fighterView.page - 1">上一页</button>
          第 {{ fighterView.page }} / {{ fighterView.pages }} 页
          <button type="button" class="ghost" :disabled="fighterView.page >= fighterView.pages" @click="fighterPage = fighterView.page + 1">下一页</button>
        </template>
      </p>
      <div class="wide" v-if="fighterView.rows.length">
        <table class="fighters">
          <thead>
            <tr>
              <th><button type="button" class="sort" :class="{ on: fighterSort === 'username' }" title="点击排序" @click="toggleSort('f', 'username')">登录账号{{ sortHint('username', fighterSort, fighterDir) }}</button></th>
              <th><button type="button" class="sort" :class="{ on: fighterSort === 'qq' }" title="点击排序" @click="toggleSort('f', 'qq')">攻打 QQ{{ sortHint('qq', fighterSort, fighterDir) }}</button></th>
              <th><button type="button" class="sort" :class="{ on: fighterSort === 'region' }" title="点击排序" @click="toggleSort('f', 'region')">区服{{ sortHint('region', fighterSort, fighterDir) }}</button></th>
              <th><button type="button" class="sort" :class="{ on: fighterSort === 'online' }" title="点击排序" @click="toggleSort('f', 'online')">状态{{ sortHint('online', fighterSort, fighterDir) }}</button></th>
              <th><button type="button" class="sort" :class="{ on: fighterSort === 'here' }" title="点击排序" @click="toggleSort('f', 'here')">人在{{ sortHint('here', fighterSort, fighterDir) }}</button></th>
              <th>cookie</th>
              <th></th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="f in fighterView.rows" :key="f.user_id">
              <td>{{ f.username }}<span v-if="fighterExpired(f)" class="off"> · 已过期</span></td>
              <td>{{ f.qq }}</td>
              <td>{{ regionText(f) }}</td>
              <td :class="f.online ? 'on' : 'off'">{{ procText(f) }}</td>
              <td>{{ f.here || "—" }}</td>
              <td><code>{{ f.cookie }}</code></td>
              <td><button type="button" class="ghost" @click="openQqLog(f)">日志</button></td>
            </tr>
          </tbody>
        </table>
      </div>
      <p v-if="!fighters.length" class="muted">还没有绑定攻打 QQ。</p>
      <p v-else-if="!shownFighters.length" class="muted">{{ hiddenExpiredFighters && !fighterFilterOn ? "过期账号的攻打 QQ 已隐藏。" : "没有符合筛选的攻打 QQ。" }}</p>
      </template>
    </template>
    <p class="err">{{ err }}</p>
  </main>
</template>
