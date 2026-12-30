<script setup>
import { computed, onMounted, ref, watch } from "vue";
import { ElSwitch } from "element-plus";
import "element-plus/es/components/switch/style/css";
import bundledItems from "../items.json";
import BattleReport from "../components/BattleReport.vue";
import RivalPage from "../components/RivalPage.vue";

const guildLevel = defineModel("guildLevel", { type: String, required: true });
const fundBuilding = defineModel("fundBuilding", { type: String, required: true });
const fundTimes = defineModel("fundTimes", { type: String, required: true });
const wishTimes = defineModel("wishTimes", { type: String, required: true });
const soulTokenTimes = defineModel("soulTokenTimes", { type: String, required: true });
const soulTimes = defineModel("soulTimes", { type: String, required: true });
const trainCount = defineModel("trainCount", { type: String, required: true });
const skillLevel = defineModel("skillLevel", { type: String, required: true });
const stoneTimes = defineModel("stoneTimes", { type: String, required: true });

const props = defineProps({
  dailyQq: { type: String, default: "" },
  tasks: { type: Array, required: true },
  jobs: { type: Array, default: () => [] },
  dailySwitching: { type: String, default: "" },
  note: { type: String, default: "" },
  thew: { default: null },
  score: { default: null },
  strikeLeft: { default: null },
  eggLeft: { default: null },
  fundBuildings: { type: Array, required: true },
  fundNote: { type: String, default: "" },
  eggNote: { type: String, default: "" },
  err: { type: String, default: "" },
  errAt: { type: String, default: "" },
  saveLevel: { type: Function, required: true },
  saveDailySwitch: { type: Function, required: true },
  runFund: { type: Function, required: true },
  runFundCycle: { type: Function, required: true },
  runGuildCamp: { type: Function, required: true },
  runCampClaim: { type: Function, required: true },
  runStrike: { type: Function, required: true },
  runEgg: { type: Function, required: true },
  runWish: { type: Function, required: true },
  runSoulToken: { type: Function, required: true },
  soulTokenOn: { type: Boolean, default: false },
  runGift: { type: Function, required: true },
  runDrop: { type: Function, required: true },
  runSoul: { type: Function, required: true },
  runBadge: { type: Function, required: true },
  runDonate: { type: Function, required: true },
  runTribute: { type: Function, required: true },
  runTrain: { type: Function, required: true },
  runTrainAll: { type: Function, required: true },
  runSkill: { type: Function, required: true },
  runStone: { type: Function, required: true },
  runFindUid: { type: Function, required: true },
  wargame: { type: Object, default: () => ({}) },
  runWargame: { type: Function, required: true },
  runWargameRetreat: { type: Function, required: true },
  arena: { type: Object, default: () => ({}) },
  worldArena: { type: Object, default: () => ({}) },
  runArena: { type: Function, required: true },
  runWorld: { type: Function, required: true },
  cancelJob: { type: Function, required: true },
  showErr: { type: Function, required: true },
});

const itemRows = ref(bundledItems);
const newItems = ref([]);
const itemQuery = ref("");
let itemLoad = 0;

const itemHits = computed(() => {
  const q = itemQuery.value.trim().toLowerCase();
  if (!q) return [];
  const out = [];
  for (const [id, name, desc] of itemRows.value) {
    if (String(id).includes(q) || name.toLowerCase().includes(q) || desc.toLowerCase().includes(q)) {
      out.push({ id, name, desc });
      if (out.length >= 40) break;
    }
  }
  return out;
});

async function loadLiveItems() {
  const serial = ++itemLoad;
  try {
    const resp = await fetch("/api/items", { credentials: "same-origin" });
    if (!resp.ok || serial !== itemLoad) return;
    const data = await resp.json();
    if (serial !== itemLoad) return;
    if (!data || !Array.isArray(data.items) || !data.items.length) return;
    itemRows.value = data.items;
    if (Array.isArray(data.new)) {
      newItems.value = data.new.map(([id, name, desc]) => ({ id, name, desc }));
    }
  } catch {
    // 接口没有数据时继续用打包进来的表。
  }
}

function onItemToggle(event) {
  const box = event.currentTarget;
  if (box && box.open) loadLiveItems();
}

onMounted(() => {
  loadLiveItems();
});

const guildTask = computed(() => props.tasks.find((it) => it.key === "公会战役") || null);
const campJob = computed(() => props.jobs.find((it) => it.kind === "guild_camp") || null);
const rewardJob = computed(() => props.jobs.find((it) => it.kind === "camp_reward") || null);
const printJob = computed(() => props.jobs.find((it) => it.kind === "camp_print") || null);
const strikeJob = computed(() => props.jobs.find((it) => it.kind === "strike") || null);
const eggJob = computed(() => props.jobs.find((it) => it.kind === "egg") || null);
const wishJob = computed(() => props.jobs.find((it) => it.kind === "wish") || null);
const soulTokenJob = computed(() => props.jobs.find((it) => it.kind === "soul_token") || null);
const giftJob = computed(() => props.jobs.find((it) => it.kind === "gift") || null);
const dropJob = computed(() => props.jobs.find((it) => it.kind === "repair_drop") || null);
const soulJob = computed(() => props.jobs.find((it) => it.kind === "soul") || null);
const badgeJob = computed(() => props.jobs.find((it) => it.kind === "badge") || null);
const donateJob = computed(() => props.jobs.find((it) => it.kind === "donate") || null);
const tributeJob = computed(() => props.jobs.find((it) => it.kind === "tribute") || null);
const trainJob = computed(() => props.jobs.find((it) => it.kind === "train_book") || null);
const skillJob = computed(() => props.jobs.find((it) => it.kind === "skill_book") || null);
const stoneJob = computed(() => props.jobs.find((it) => it.kind === "stone") || null);
const findJob = computed(() => props.jobs.find((it) => it.kind === "find_uid") || null);
const findUid = ref("");
const fundJob = computed(() => props.jobs.find((it) => it.kind === "fund") || null);
const wgJob = computed(() => props.jobs.find((it) => it.kind === "wargame") || null);
const arenaJob = computed(() => props.jobs.find((it) => it.kind === "arena") || null);
const worldJob = computed(() => props.jobs.find((it) => it.kind === "world") || null);
const wgQuery = ref("");
const wgLevel = ref("0");
const wgPage = ref(1);
const wgPageText = ref("1");
const wgSize = 10;

const wgBoard = computed(() => props.wargame || {});
const wgBattle = computed(() => wgBoard.value.battle || null);
const wgSites = computed(() => (Array.isArray(wgBoard.value.sites) ? wgBoard.value.sites : []));
const wgLevels = computed(() => {
  const set = new Set();
  for (const row of wgSites.value) {
    if (row.lv) set.add(row.lv);
  }
  return [...set].sort((a, b) => a - b);
});
const wgShown = computed(() => {
  const q = wgQuery.value.trim().toLowerCase();
  const lv = Number(wgLevel.value) || 0;
  return wgSites.value.filter((row) => {
    if (lv && Number(row.lv) !== lv) return false;
    if (!q) return true;
    return String(row.name || "").toLowerCase().includes(q)
      || String(row.country || "").toLowerCase().includes(q);
  });
});
const wgPages = computed(() => Math.max(1, Math.ceil(wgShown.value.length / wgSize)));
const wgSlice = computed(() => {
  const page = Math.min(Math.max(1, wgPage.value), wgPages.value);
  const start = (page - 1) * wgSize;
  return wgShown.value.slice(start, start + wgSize);
});
const wgPageNo = computed(() => Math.min(Math.max(1, wgPage.value), wgPages.value));

watch([wgQuery, wgLevel], () => {
  wgPage.value = 1;
});

watch(wgPageNo, (n) => {
  wgPageText.value = String(n);
});

function jumpWgPage() {
  const n = Number(String(wgPageText.value).trim());
  if (!Number.isFinite(n)) {
    wgPageText.value = String(wgPageNo.value);
    return;
  }
  wgPage.value = Math.trunc(n);
  wgPageText.value = String(wgPageNo.value);
}

function liveText(n) {
  if (n === null || n === undefined || n === "") return "还没读到";
  const num = Number(n);
  if (!Number.isFinite(num)) return "还没读到";
  return Math.trunc(num).toLocaleString("zh-CN");
}

function powerText(n) {
  const num = Number(n);
  if (!Number.isFinite(num) || num <= 0) return "—";
  return Math.trunc(num).toLocaleString("zh-CN");
}

function wgState(row) {
  if (!row || row.empty || !row.uid) return "空场";
  if (row.mine) return "自己";
  if (row.truce) return "停战";
  if (row.home) return "本国";
  return "可进攻";
}

function canHit(row) {
  return !!(row && row.uid && !row.mine && !row.truce);
}

function occupyText(occ) {
  if (!occ || !occ.id) return "";
  const lv = occ.lv ? `${occ.lv}级` : "";
  let text = `自己占着${lv}场地 ${occ.id}`;
  const end = Number(occ.end);
  if (Number.isFinite(end) && end > 0) {
    const mins = Math.max(0, Math.round((end * 1000 - Date.now()) / 60000));
    text += `，大约还有 ${mins} 分钟`;
  }
  return text;
}
</script>

<template>
  <section>
    <h2>活动助手</h2>
    <p v-if="dailyQq">攻打 QQ {{ dailyQq }}</p>
    <p v-else class="muted">还没绑定攻打 QQ。先在上方登录并扫码。</p>
    <details class="campaign-box">
      <summary>全图找人</summary>
      <form class="lock-row" @submit.prevent="runFindUid(findUid).catch((e) => showErr(e.message))">
        <span class="switch">全图找人</span>
        <label>用户 UID<input v-model="findUid" inputmode="numeric" required /></label>
        <button type="submit">开始扫描</button>
      </form>
      <p v-if="findJob" class="find-result">{{ findJob.status }} {{ findJob.detail }}<button v-if="findJob.status === '排队' || findJob.status === '正在做'" type="button" class="ghost" @click="cancelJob(findJob).catch((e) => showErr(e.message))">关停</button></p>
      <p class="muted">输入 UID 后开始扫描。首都和相邻城不扫。找到后结果写在上面。</p>
    </details>
    <details class="campaign-box">
      <summary>一键献礼</summary>
      <form class="lock-row" @submit.prevent="runTribute().catch((e) => showErr(e.message))">
        <span class="switch">一键献礼</span>
        <button type="submit">开始</button>
      </form>
      <p v-if="tributeJob">{{ tributeJob.status }} {{ tributeJob.detail }}<button v-if="tributeJob.status === '排队' || tributeJob.status === '正在做'" type="button" class="ghost" @click="cancelJob(tributeJob).catch((e) => showErr(e.message))">关停</button></p>
      <p class="muted">按顺序做完献礼相关步骤，最后清理背包。</p>
    </details>
    <details class="campaign-box">
      <summary>公会战役</summary>
      <div v-if="guildTask" class="campaign-line">
        <span class="switch">{{ guildTask.name }}</span>
        <span class="campaign-ops">
          <el-switch
            class="daily-switch"
            size="large"
            inline-prompt
            active-text="开"
            inactive-text="关"
            :model-value="guildTask.on"
            :loading="dailySwitching === guildTask.key"
            :disabled="guildTask.locked"
            @change="saveDailySwitch(guildTask, $event)"
          />
          <span v-if="guildTask.locked" class="muted">功能尚在恢复中...</span>
          <span class="muted">今日 {{ guildTask.done }}/{{ guildTask.max }}</span>
        </span>
      </div>
      <form class="lock-row" @submit.prevent="saveLevel().catch((e) => showErr(e.message))">
        <span class="switch">攻打等级</span>
        <label>等级<input v-model="guildLevel" class="mins" inputmode="numeric" required /></label>
        <button type="submit">保存</button>
        <button type="button" @click="runGuildCamp().catch((e) => showErr(e.message))">进攻</button>
        <button type="button" @click="runCampClaim('camp_reward').catch((e) => showErr(e.message))">领奖励</button>
        <button type="button" @click="runCampClaim('camp_print').catch((e) => showErr(e.message))">领图纸</button>
      </form>
      <p v-if="note" class="muted">{{ note }}</p>
      <p v-if="campJob">{{ campJob.status }} {{ campJob.detail }}<button v-if="campJob.status === '排队' || campJob.status === '正在做'" type="button" class="ghost" @click="cancelJob(campJob).catch((e) => showErr(e.message))">关停</button></p>
      <p v-if="rewardJob">战役奖励 {{ rewardJob.status }} {{ rewardJob.detail }}<button v-if="rewardJob.status === '排队' || rewardJob.status === '正在做'" type="button" class="ghost" @click="cancelJob(rewardJob).catch((e) => showErr(e.message))">关停</button></p>
      <p v-if="printJob">图纸 {{ printJob.status }} {{ printJob.detail }}<button v-if="printJob.status === '排队' || printJob.status === '正在做'" type="button" class="ghost" @click="cancelJob(printJob).catch((e) => showErr(e.message))">关停</button></p>
      <p>体力 {{ liveText(thew) }} · 当前积分 {{ liveText(score) }}</p>
      <p class="muted">周五 10:00 到周六 22:00 可进攻和领奖。点进攻会打到体力不够。领奖励和领图纸要单独点。</p>
    </details>
    <details class="campaign-box">
      <summary>军事演习</summary>
      <form class="lock-row" @submit.prevent="runWargame().catch((e) => showErr(e.message))">
        <span class="switch">军事演习</span>
        <button type="submit">刷新场地</button>
        <label>等级
          <select v-model="wgLevel">
            <option value="0">全部</option>
            <option v-for="lv in wgLevels" :key="lv" :value="String(lv)">{{ lv }}级</option>
          </select>
        </label>
        <label>查找<input v-model="wgQuery" placeholder="名字或国家" /></label>
      </form>
      <p v-if="wgJob && (wgJob.status === '排队' || wgJob.status === '正在做')">{{ wgJob.status }} {{ wgJob.detail }}<button type="button" class="ghost" @click="cancelJob(wgJob).catch((e) => showErr(e.message))">关停</button></p>
      <p v-if="wgBoard.result">{{ wgBoard.result }}</p>
      <BattleReport :battle="wgBattle" />
      <p>剩余次数 {{ liveText(wgBoard.token) }}<span v-if="occupyText(wgBoard.occupy)"> · {{ occupyText(wgBoard.occupy) }}</span>
        <button v-if="wgBoard.occupy && wgBoard.occupy.id" type="button" class="ghost" @click="runWargameRetreat(wgBoard.occupy.id).catch((e) => showErr(e.message))">撤退</button>
      </p>
      <p class="muted">点刷新场地。选一个人进攻。战报默认收着，点开再看。打过的记录在个人中心。</p>
      <p v-if="!wgSites.length" class="muted">还没有场地。点刷新场地。</p>
      <p v-else-if="!wgShown.length" class="muted">这个筛选下没有人</p>
      <div v-else class="wide">
        <table class="wg">
          <thead>
            <tr><th>等级</th><th>玩家</th><th>战力</th><th>国家</th><th>状态</th><th></th></tr>
          </thead>
          <tbody>
            <tr v-for="row in wgSlice" :key="row.id + ':' + row.uid">
              <td>{{ row.lv ? row.lv + "级" : "—" }}</td>
              <td>{{ row.empty || !row.uid ? "空场" : row.name }}</td>
              <td>{{ row.empty || !row.uid ? "—" : powerText(row.power) }}</td>
              <td>{{ row.country || "—" }}</td>
              <td>{{ wgState(row) }}</td>
              <td>
                <button type="button" :disabled="!canHit(row)" @click="runWargame(row).catch((e) => showErr(e.message))">进攻</button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <p v-if="wgPages > 1" class="pager">
        <button type="button" class="ghost" :disabled="wgPageNo <= 1" @click="wgPage = wgPageNo - 1">上一页</button>
        <label>页码<input v-model="wgPageText" class="mins" inputmode="numeric" @change="jumpWgPage" /></label>
        / {{ wgPages }}
        <button type="button" class="ghost" :disabled="wgPageNo >= wgPages" @click="wgPage = wgPageNo + 1">下一页</button>
      </p>
    </details>
    <RivalPage
      title="国家争霸"
      home="名次是本国内部的。"
      :board="arena"
      :job="arenaJob"
      :run="runArena"
      :cancel-job="cancelJob"
      :show-err="showErr"
    />
    <RivalPage
      title="超级争霸"
      home="名单不分国家。"
      :board="worldArena"
      :job="worldJob"
      :run="runWorld"
      :cancel-job="cancelJob"
      :show-err="showErr"
    />
    <details class="campaign-box">
      <summary>精准打击</summary>
      <form class="lock-row" @submit.prevent="runStrike().catch((e) => showErr(e.message))">
        <span class="switch">精准打击</span>
        <button type="submit">打击</button>
      </form>
      <p v-if="strikeJob">{{ strikeJob.status }} {{ strikeJob.detail }}<button v-if="strikeJob.status === '排队' || strikeJob.status === '正在做'" type="button" class="ghost" @click="cancelJob(strikeJob).catch((e) => showErr(e.message))">关停</button></p>
      <p>剩余次数 {{ liveText(strikeLeft) }}</p>
      <p class="muted">点打击会打到次数用完。不领圈数奖励。</p>
    </details>
    <details class="campaign-box">
      <summary>成就拨款</summary>
      <form class="lock-row" @submit.prevent="runFund(fundBuilding, fundTimes).catch((e) => showErr(e.message))">
        <span class="switch">成就拨款</span>
        <label>建筑
          <select v-model="fundBuilding" class="fund-building" required>
            <option value="" disabled>选择建筑</option>
            <option v-for="b in fundBuildings" :key="b.id" :value="b.id">{{ b.name }}</option>
          </select>
        </label>
        <label>次数<input v-model="fundTimes" class="mins" inputmode="numeric" required /></label>
        <button type="submit">拨款</button>
        <button type="button" @click="runFundCycle().catch((e) => showErr(e.message))">一键循环拨款</button>
      </form>
      <p v-if="fundJob">{{ fundJob.status }} {{ fundJob.detail }}<button v-if="fundJob.status === '排队' || fundJob.status === '正在做'" type="button" class="ghost" @click="cancelJob(fundJob).catch((e) => showErr(e.message))">关停</button></p>
      <p v-if="fundNote" class="muted">{{ fundNote }}</p>
      <p class="muted">次数 1 到 999。一键循环会按顺序把每栋拨到不能再拨。</p>
    </details>
    <details class="campaign-box">
      <summary>欢乐砸彩蛋</summary>
      <form class="lock-row" @submit.prevent="runEgg().catch((e) => showErr(e.message))">
        <span class="switch">欢乐砸彩蛋</span>
        <button type="submit">全部砸开</button>
      </form>
      <p v-if="eggJob">{{ eggJob.status }} {{ eggJob.detail }}<button v-if="eggJob.status === '排队' || eggJob.status === '正在做'" type="button" class="ghost" @click="cancelJob(eggJob).catch((e) => showErr(e.message))">关停</button></p>
      <p v-if="eggNote" class="muted">{{ eggNote }}</p>
      <p>还可以开 {{ liveText(eggLeft) }} 个</p>
      <p class="muted">全部砸开。每个消耗 1 个金锤，得到 1 张 200 万石油卡。</p>
    </details>
    <details class="campaign-box">
      <summary>许愿树</summary>
      <form class="lock-row" @submit.prevent="runWish(wishTimes).catch((e) => showErr(e.message))">
        <span class="switch">许愿树抽奖</span>
        <label>次数<input v-model="wishTimes" class="mins" inputmode="numeric" required /></label>
        <button type="submit">抽奖</button>
      </form>
      <p v-if="wishJob">{{ wishJob.status }} {{ wishJob.detail }}<button v-if="wishJob.status === '排队' || wishJob.status === '正在做'" type="button" class="ghost" @click="cancelJob(wishJob).catch((e) => showErr(e.message))">关停</button></p>
      <p class="muted">按填写的次数抽。次数 1 到 999。</p>
    </details>
    <details v-if="soulTokenOn" class="campaign-box">
      <summary>军魂领悟令</summary>
      <form class="lock-row" @submit.prevent="runSoulToken(soulTokenTimes).catch((e) => showErr(e.message))">
        <span class="switch">购买军魂领悟令</span>
        <label>个数<input v-model="soulTokenTimes" class="mins" inputmode="numeric" required /></label>
        <button type="submit">购买</button>
      </form>
      <p v-if="soulTokenJob">{{ soulTokenJob.status }} {{ soulTokenJob.detail }}<button v-if="soulTokenJob.status === '排队' || soulTokenJob.status === '正在做'" type="button" class="ghost" @click="cancelJob(soulTokenJob).catch((e) => showErr(e.message))">关停</button></p>
      <p class="muted">按填写的个数买。每个花 20 勋章。个数 1 到 999。</p>
    </details>
    <details class="campaign-box">
      <summary>献礼宝箱</summary>
      <form class="lock-row" @submit.prevent="runGift().catch((e) => showErr(e.message))">
        <span class="switch">开启献礼宝箱</span>
        <button type="submit">全部打开</button>
      </form>
      <p v-if="giftJob">{{ giftJob.status }} {{ giftJob.detail }}<button v-if="giftJob.status === '排队' || giftJob.status === '正在做'" type="button" class="ghost" @click="cancelJob(giftJob).catch((e) => showErr(e.message))">关停</button></p>
      <p class="muted">打开背包里的献礼宝箱。</p>
    </details>
    <details class="campaign-box">
      <summary>建筑修复卡</summary>
      <form class="lock-row" @submit.prevent="runDrop().catch((e) => showErr(e.message))">
        <span class="switch">摧毁建筑修复卡</span>
        <button type="submit">全部摧毁</button>
      </form>
      <p v-if="dropJob">{{ dropJob.status }} {{ dropJob.detail }}<button v-if="dropJob.status === '排队' || dropJob.status === '正在做'" type="button" class="ghost" @click="cancelJob(dropJob).catch((e) => showErr(e.message))">关停</button></p>
      <p class="muted">摧毁背包里的建筑修复卡，不修复建筑。</p>
    </details>
    <details class="campaign-box">
      <summary>将魂兑换</summary>
      <form class="lock-row" @submit.prevent="runSoul(soulTimes).catch((e) => showErr(e.message))">
        <span class="switch">将魂兑换</span>
        <label>次数<input v-model="soulTimes" class="mins" inputmode="numeric" required /></label>
        <button type="submit">兑换</button>
      </form>
      <p v-if="soulJob">{{ soulJob.status }} {{ soulJob.detail }}<button v-if="soulJob.status === '排队' || soulJob.status === '正在做'" type="button" class="ghost" @click="cancelJob(soulJob).catch((e) => showErr(e.message))">关停</button></p>
      <p class="muted">按填写的次数兑换。次数 1 到 999。</p>
    </details>
    <details class="campaign-box">
      <summary>献礼徽章宝箱</summary>
      <form class="lock-row" @submit.prevent="runBadge().catch((e) => showErr(e.message))">
        <span class="switch">开启献礼徽章宝箱</span>
        <button type="submit">全部打开</button>
      </form>
      <p v-if="badgeJob">{{ badgeJob.status }} {{ badgeJob.detail }}<button v-if="badgeJob.status === '排队' || badgeJob.status === '正在做'" type="button" class="ghost" @click="cancelJob(badgeJob).catch((e) => showErr(e.message))">关停</button></p>
      <p class="muted">打开背包里的献礼徽章宝箱。</p>
    </details>
    <details class="campaign-box">
      <summary>捐献献礼徽章</summary>
      <form class="lock-row" @submit.prevent="runDonate().catch((e) => showErr(e.message))">
        <span class="switch">捐献献礼徽章</span>
        <button type="submit">捐献</button>
      </form>
      <p v-if="donateJob">{{ donateJob.status }} {{ donateJob.detail }}<button v-if="donateJob.status === '排队' || donateJob.status === '正在做'" type="button" class="ghost" @click="cancelJob(donateJob).catch((e) => showErr(e.message))">关停</button></p>
      <p class="muted">捐献背包里的献礼徽章。</p>
    </details>
    <details class="campaign-box">
      <summary>英雄训练册</summary>
      <form class="lock-row" @submit.prevent="runTrain(trainCount).catch((e) => showErr(e.message))">
        <span class="switch">英雄训练册</span>
        <label>本数<input v-model="trainCount" class="mins" inputmode="numeric" required /></label>
        <button type="submit">使用</button>
        <button type="button" @click="runTrainAll().catch((e) => showErr(e.message))">抽光</button>
      </form>
      <p v-if="trainJob">{{ trainJob.status }} {{ trainJob.detail }}<button v-if="trainJob.status === '排队' || trainJob.status === '正在做'" type="button" class="ghost" @click="cancelJob(trainJob).catch((e) => showErr(e.message))">关停</button></p>
      <p class="muted">给正在训练的英雄用填写的本数。抽光会用完背包里的训练册。</p>
    </details>
    <details class="campaign-box">
      <summary>参谋技能书</summary>
      <form class="lock-row" @submit.prevent="runSkill(skillLevel).catch((e) => showErr(e.message))">
        <span class="switch">合成参谋技能书</span>
        <label>等级<input v-model="skillLevel" class="mins" inputmode="numeric" required /></label>
        <button type="submit">合成</button>
      </form>
      <p v-if="skillJob">{{ skillJob.status }} {{ skillJob.detail }}<button v-if="skillJob.status === '排队' || skillJob.status === '正在做'" type="button" class="ghost" @click="cancelJob(skillJob).catch((e) => showErr(e.message))">关停</button></p>
      <p class="muted">两本合成一本。等级 1 到 10。不足两本不能合成。</p>
    </details>
    <details class="campaign-box">
      <summary>购买保护石</summary>
      <form class="lock-row" @submit.prevent="runStone(stoneTimes).catch((e) => showErr(e.message))">
        <span class="switch">购买保护石</span>
        <label>次数<input v-model="stoneTimes" class="mins" inputmode="numeric" required /></label>
        <button type="submit">购买</button>
      </form>
      <p v-if="stoneJob">{{ stoneJob.status }} {{ stoneJob.detail }}<button v-if="stoneJob.status === '排队' || stoneJob.status === '正在做'" type="button" class="ghost" @click="cancelJob(stoneJob).catch((e) => showErr(e.message))">关停</button></p>
      <p class="muted">按次数购买保护石。每个花费 2。次数 1 到 999。</p>
    </details>
    <details class="campaign-box" @toggle="onItemToggle">
      <summary>道具表</summary>
      <form class="lock-row" @submit.prevent>
        <label>查找<input v-model="itemQuery" placeholder="编号或名称" /></label>
      </form>
      <p class="muted">输入编号或名称查找。共 {{ itemRows.length }} 条。</p>
      <p v-if="itemQuery.trim() && !itemHits.length" class="muted">没有这个道具</p>
      <p v-for="it in itemHits" :key="it.id"><b>{{ it.id }}</b> {{ it.name }}<span class="muted"> {{ it.desc }}</span></p>
      <div v-if="newItems.length" class="item-part">
        <h3>新出的道具</h3>
        <p class="muted">新出 {{ newItems.length }} 个。</p>
        <p v-for="it in newItems" :key="'new-' + it.id"><b>{{ it.id }}</b> {{ it.name }}<span class="muted"> {{ it.desc }}</span></p>
      </div>
    </details>
    <p v-if="err && errAt === 'activity'" class="err">{{ err }}</p>
  </section>
</template>
