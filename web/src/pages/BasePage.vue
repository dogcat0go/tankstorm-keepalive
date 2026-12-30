<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import FoldPart from "../components/FoldPart.vue";
import JobGain from "../components/JobGain.vue";

const count = defineModel("count", { type: String, required: true });
const army = defineModel("army", { type: String, required: true });
const factoryCount = defineModel("factoryCount", { type: String, required: true });
const aaCount = defineModel("aaCount", { type: String, required: true });
const drinkCount = defineModel("drinkCount", { type: String, required: true });
const admiralCount = defineModel("admiralCount", { type: String, required: true });
const admiral10Count = defineModel("admiral10Count", { type: String, required: true });
const agentCount = defineModel("agentCount", { type: String, required: true });
const boxMidCount = defineModel("boxMidCount", { type: String, required: true });
const boxHighCount = defineModel("boxHighCount", { type: String, required: true });
const generalCount = defineModel("generalCount", { type: String, required: true });
const staffCount = defineModel("staffCount", { type: String, required: true });
const labPickCount = defineModel("labPickCount", { type: String, required: true });
const autoCount = defineModel("autoCount", { type: String, required: true });
const lab50Count = defineModel("lab50Count", { type: String, required: true });
const lab10Count = defineModel("lab10Count", { type: String, required: true });
const plant50Count = defineModel("plant50Count", { type: String, required: true });
const auto50Count = defineModel("auto50Count", { type: String, required: true });

const props = defineProps({
  dailyQq: { type: String, default: "" },
  jobs: { type: Array, required: true },
  blast: { default: null },
  metal: { default: null },
  oil: { default: null },
  credit: { default: null },
  pop: { default: null },
  cards: { type: Object, default: () => ({}) },
  resourceCatalog: { type: Array, default: () => [] },
  resourceCards: { default: null },
  cleanCatalog: { type: Array, default: () => [] },
  cleanItems: { default: null },
  dropCatalog: { type: Array, default: () => [] },
  dropItems: { default: null },
  note: { type: String, default: "" },
  err: { type: String, default: "" },
  errAt: { type: String, default: "" },
  runBlast: { type: Function, required: true },
  runFactory: { type: Function, required: true },
  runCards: { type: Function, required: true },
  saveResourceCards: { type: Function, required: true },
  runClean: { type: Function, required: true },
  saveClean: { type: Function, required: true },
  runDrop: { type: Function, required: true },
  saveDrop: { type: Function, required: true },
  runDraw: { type: Function, required: true },
  runBox: { type: Function, required: true },
  runPick: { type: Function, required: true },
  runLab50: { type: Function, required: true },
  runLab10: { type: Function, required: true },
  runPlant50: { type: Function, required: true },
  runAuto50: { type: Function, required: true },
  cancelJob: { type: Function, required: true },
  showErr: { type: Function, required: true },
});

const picked = ref([]);
const cardNote = ref("");
const catalog = computed(() => props.resourceCatalog || []);
const cleanPicked = ref([]);
const cleanNote = ref("");
const cleanList = computed(() => props.cleanCatalog || []);
const dropPicked = ref([]);
const dropNote = ref("");
const dropList = computed(() => props.dropCatalog || []);
let appliedCards = null;
let appliedClean = null;
let appliedDrop = null;

watch(
  [() => (props.resourceCards == null ? null : props.resourceCards.map((id) => Number(id)).join(",")),
    () => catalog.value.map((card) => card.id).join(",")],
  ([sig]) => {
    if (sig == null) {
      if (!picked.value.length) picked.value = catalog.value.map((card) => card.id);
      return;
    }
    if (sig === appliedCards) return;
    appliedCards = sig;
    picked.value = sig ? sig.split(",").map((id) => Number(id)) : [];
  },
  { immediate: true },
);

watch(
  [() => (props.cleanItems == null ? null : props.cleanItems.map((id) => Number(id)).join(",")),
    () => cleanList.value.map((item) => item.id).join(",")],
  ([sig]) => {
    if (sig == null) {
      if (!cleanPicked.value.length) cleanPicked.value = cleanList.value.map((item) => item.id);
      return;
    }
    if (sig === appliedClean) return;
    appliedClean = sig;
    cleanPicked.value = sig ? sig.split(",").map((id) => Number(id)) : [];
  },
  { immediate: true },
);

watch(
  [() => (props.dropItems == null ? null : props.dropItems.map((id) => Number(id)).join(",")),
    () => dropList.value.map((item) => item.id).join(",")],
  ([sig]) => {
    if (sig == null) {
      if (!dropPicked.value.length) dropPicked.value = dropList.value.map((item) => item.id);
      return;
    }
    if (sig === appliedDrop) return;
    appliedDrop = sig;
    dropPicked.value = sig ? sig.split(",").map((id) => Number(id)) : [];
  },
  { immediate: true },
);

function cardOn(id) {
  return picked.value.includes(id);
}

function cleanOn(id) {
  return cleanPicked.value.includes(id);
}

function dropOn(id) {
  return dropPicked.value.includes(id);
}

function toggleClean(id, on) {
  cleanNote.value = "";
  const set = new Set(cleanPicked.value);
  if (on) set.add(id);
  else set.delete(id);
  cleanPicked.value = cleanList.value.filter((item) => set.has(item.id)).map((item) => item.id);
}

async function saveCleanItems() {
  cleanNote.value = "";
  if (!cleanPicked.value.length) throw new Error("至少选一种物品");
  const saved = await props.saveClean(cleanPicked.value.slice());
  if (Array.isArray(saved)) cleanPicked.value = saved.map((id) => Number(id));
  cleanNote.value = "已保存。清理时按这个名单使用。";
}

function toggleDrop(id, on) {
  dropNote.value = "";
  const set = new Set(dropPicked.value);
  if (on) set.add(id);
  else set.delete(id);
  dropPicked.value = dropList.value.filter((item) => set.has(item.id)).map((item) => item.id);
}

async function saveDropItems() {
  dropNote.value = "";
  if (!dropPicked.value.length) throw new Error("至少选一种物品");
  const saved = await props.saveDrop(dropPicked.value.slice());
  if (Array.isArray(saved)) dropPicked.value = saved.map((id) => Number(id));
  dropNote.value = "已保存。摧毁时按这个名单。";
}

function toggleCard(id, on) {
  cardNote.value = "";
  const set = new Set(picked.value);
  if (on) set.add(id);
  else set.delete(id);
  picked.value = catalog.value.filter((card) => set.has(card.id)).map((card) => card.id);
}

async function saveCards() {
  cardNote.value = "";
  if (!picked.value.length) throw new Error("至少选一种资源卡");
  const saved = await props.saveResourceCards(picked.value.slice());
  if (Array.isArray(saved)) picked.value = saved.map((id) => Number(id));
  cardNote.value = "已保存。开卡按面额从小到大。";
}

const page = ref(null);
const recentScroller = ref(null);
const recentOpen = ref(true);
let recentObserver;
let recentSeen;

function fitRecent() {
  const root = page.value;
  if (!root) return;
  const dock = root.querySelector(".recent-dock");
  const scroller = recentScroller.value;
  if (scroller) scroller.style.maxHeight = "";
  const mobile = window.matchMedia("(max-width: 720px)").matches && getComputedStyle(root).display !== "none";
  if (!mobile || !dock) {
    root.style.paddingBottom = "";
    return;
  }
  const pad = `${dock.offsetHeight}px`;
  if (root.style.paddingBottom !== pad) root.style.paddingBottom = pad;
}

function bindRecent() {
  recentObserver?.disconnect();
  const dock = page.value?.querySelector(".recent-dock");
  if (dock && recentObserver) recentObserver.observe(dock);
  fitRecent();
}

onMounted(() => {
  recentObserver = new ResizeObserver(() => fitRecent());
  recentSeen = new IntersectionObserver(() => fitRecent());
  if (page.value) recentSeen.observe(page.value);
  bindRecent();
  window.addEventListener("resize", fitRecent);
});

onBeforeUnmount(() => {
  window.removeEventListener("resize", fitRecent);
  recentObserver?.disconnect();
  recentSeen?.disconnect();
});

watch(recentScroller, () => nextTick(bindRecent));
watch(() => props.jobs, () => nextTick(fitRecent));
watch(recentOpen, () => nextTick(fitRecent));

function resText(n) {
  if (n === null || n === undefined || n === "") return "还没读到";
  const num = Number(n);
  if (!Number.isFinite(num)) return "还没读到";
  return Math.trunc(num).toLocaleString("zh-CN");
}
</script>

<template>
  <section ref="page" class="base-page">
    <h2>基地战</h2>
    <p v-if="dailyQq">攻打 QQ {{ dailyQq }}</p>
    <p v-else class="muted">还没绑定攻打 QQ。先在上方登录并扫码。</p>
    <h2>基地内资源</h2>
    <p>金属 {{ resText(metal) }} · 石油 {{ resText(oil) }}</p>
    <p>勋章 {{ resText(credit) }} · 人口 {{ resText(pop) }}</p>
    <p>高级将领卡 {{ resText(cards.general) }} · 参谋卡 {{ resText(cards.staff) }} · 实验卡 {{ resText(cards.lab) }} · 工厂探索卡 {{ resText(cards.plant) }} · 自动化探索卡 {{ resText(cards.auto) }} · 豪饮卡 {{ resText(cards.drink) }} · 紫色特工令 {{ resText(cards.agent) }}</p>
    <p>中级补给箱 {{ resText(cards.box_mid) }} · 中级钥匙 {{ resText(cards.box_mid_key) }} · 高级补给箱 {{ resText(cards.box_high) }} · 高级钥匙 {{ resText(cards.box_high_key) }}</p>
    <p>招募卡自选 {{ resText(cards.recruit) }} · 探索卡自选 {{ resText(cards.explore) }}</p>
    <p class="muted">进入这一页会读取这些卡的剩余张数。</p>
    <fieldset class="locked-area">
      <details class="campaign-box">
        <summary>使用物品</summary>
        <FoldPart title="使用背包物品">
          <form class="lock-row" @submit.prevent="runCards(picked.slice()).catch((e) => showErr(e.message))">
            <span class="switch">开资源卡</span>
            <button type="submit">开卡</button>
          </form>
          <div class="card-picks">
            <label v-for="card in catalog" :key="card.id" class="choice">
              <input type="checkbox" :checked="cardOn(card.id)" @change="toggleCard(card.id, $event.target.checked)" />
              {{ card.name }}
            </label>
          </div>
          <form class="lock-row" @submit.prevent="saveCards().catch((e) => showErr(e.message))">
            <button type="submit" class="ghost">保存</button>
            <span v-if="cardNote" class="muted">{{ cardNote }}</span>
          </form>
          <p class="muted">先打开资源包，再开勾上的资源卡。保存后下次进来还是这份。</p>
        </FoldPart>
        <FoldPart title="清理背包">
          <form class="lock-row" @submit.prevent="runClean(cleanPicked.slice()).catch((e) => showErr(e.message))">
            <span class="switch">清理勾选的物品</span>
            <button type="submit">清理</button>
          </form>
          <div class="card-picks">
            <label v-for="item in cleanList" :key="item.id" class="choice">
              <input type="checkbox" :checked="cleanOn(item.id)" @change="toggleClean(item.id, $event.target.checked)" />
              {{ item.name }}
            </label>
          </div>
          <form class="lock-row" @submit.prevent="saveCleanItems().catch((e) => showErr(e.message))">
            <button type="submit" class="ghost">保存</button>
            <span v-if="cleanNote" class="muted">{{ cleanNote }}</span>
          </form>
          <p class="muted">勾上的按背包数量使用。自选宝箱会平均分开。保存后下次进来还是这份。</p>
        </FoldPart>
        <FoldPart title="摧毁物品">
          <form class="lock-row" @submit.prevent="runDrop(dropPicked.slice()).catch((e) => showErr(e.message))">
            <span class="switch">摧毁勾选的物品</span>
            <button type="submit">摧毁</button>
          </form>
          <div class="card-picks">
            <label v-for="item in dropList" :key="item.id" class="choice">
              <input type="checkbox" :checked="dropOn(item.id)" @change="toggleDrop(item.id, $event.target.checked)" />
              {{ item.name }}
            </label>
          </div>
          <form class="lock-row" @submit.prevent="saveDropItems().catch((e) => showErr(e.message))">
            <button type="submit" class="ghost">保存</button>
            <span v-if="dropNote" class="muted">{{ dropNote }}</span>
          </form>
          <p class="muted">勾上的按背包数量摧毁。布防图不建造，建筑修复卡不修复。保存后下次进来还是这份。</p>
        </FoldPart>
        <FoldPart title="抽卡">
          <form class="lock-row" @submit.prevent="runDraw('haoyin', drinkCount).catch((e) => showErr(e.message))">
            <span class="switch">英雄豪饮</span>
            <span class="card-have">豪饮卡 {{ resText(cards.drink) }}</span>
            <label>卡数量<input v-model="drinkCount" class="mins" inputmode="numeric" required /></label>
            <button type="submit">抽取</button>
          </form>
          <form class="lock-row" @submit.prevent="runDraw('admiral', admiralCount).catch((e) => showErr(e.message))">
            <span class="switch">高级将领单抽</span>
            <span class="card-have">高级将领卡 {{ resText(cards.general) }}</span>
            <label>卡数量<input v-model="admiralCount" class="mins" inputmode="numeric" required /></label>
            <button type="submit">抽取</button>
          </form>
          <form class="lock-row" @submit.prevent="runDraw('admiral10', admiral10Count).catch((e) => showErr(e.message))">
            <span class="switch">高级将领十连</span>
            <span class="card-have">高级将领卡 {{ resText(cards.general) }}</span>
            <label>卡数量<input v-model="admiral10Count" class="mins" inputmode="numeric" required /></label>
            <button type="submit">抽取</button>
          </form>
          <form class="lock-row" @submit.prevent="runDraw('agent10', agentCount).catch((e) => showErr(e.message))">
            <span class="switch">紫色特工令十连</span>
            <span class="card-have">紫色特工令 {{ resText(cards.agent) }}</span>
            <label>数量<input v-model="agentCount" class="mins" inputmode="numeric" required /></label>
            <button type="submit">抽取</button>
          </form>
          <p class="muted">数量是要消耗的卡。十连至少 10 张。不够就停。点下去会先确认。</p>
        </FoldPart>
        <FoldPart title="补给箱">
          <form class="lock-row" @submit.prevent="runBox('box_mid', boxMidCount).catch((e) => showErr(e.message))">
            <span class="switch">中级补给箱十连</span>
            <span class="card-have">箱子 {{ resText(cards.box_mid) }} · 钥匙 {{ resText(cards.box_mid_key) }}</span>
            <label>数量<input v-model="boxMidCount" class="mins" inputmode="numeric" required /></label>
            <button type="submit">开启</button>
          </form>
          <form class="lock-row" @submit.prevent="runBox('box_high', boxHighCount).catch((e) => showErr(e.message))">
            <span class="switch">高级补给箱十连</span>
            <span class="card-have">箱子 {{ resText(cards.box_high) }} · 钥匙 {{ resText(cards.box_high_key) }}</span>
            <label>数量<input v-model="boxHighCount" class="mins" inputmode="numeric" required /></label>
            <button type="submit">开启</button>
          </form>
          <p class="muted">数量是要开的箱子个数。一次开 10 个，不够 10 就停。点下去会先确认。</p>
        </FoldPart>
        <FoldPart title="换卡">
          <form class="lock-row" @submit.prevent="runPick('pick_general', generalCount).catch((e) => showErr(e.message))">
            <span class="switch">换高级将领卡</span>
            <span class="card-have">招募卡自选 {{ resText(cards.recruit) }} · 高级将领卡 {{ resText(cards.general) }}</span>
            <label>数量<input v-model="generalCount" class="mins" inputmode="numeric" required /></label>
            <button type="submit">兑换</button>
          </form>
          <form class="lock-row" @submit.prevent="runPick('pick_staff', staffCount).catch((e) => showErr(e.message))">
            <span class="switch">换参谋卡</span>
            <span class="card-have">招募卡自选 {{ resText(cards.recruit) }} · 参谋卡 {{ resText(cards.staff) }}</span>
            <label>数量<input v-model="staffCount" class="mins" inputmode="numeric" required /></label>
            <button type="submit">兑换</button>
          </form>
          <form class="lock-row" @submit.prevent="runPick('pick_lab', labPickCount).catch((e) => showErr(e.message))">
            <span class="switch">换实验卡</span>
            <span class="card-have">探索卡自选 {{ resText(cards.explore) }} · 实验卡 {{ resText(cards.lab) }}</span>
            <label>数量<input v-model="labPickCount" class="mins" inputmode="numeric" required /></label>
            <button type="submit">兑换</button>
          </form>
          <form class="lock-row" @submit.prevent="runPick('pick_auto', autoCount).catch((e) => showErr(e.message))">
            <span class="switch">换自动化探索卡</span>
            <span class="card-have">探索卡自选 {{ resText(cards.explore) }} · 自动化探索卡 {{ resText(cards.auto) }}</span>
            <label>数量<input v-model="autoCount" class="mins" inputmode="numeric" required /></label>
            <button type="submit">兑换</button>
          </form>
          <p class="muted">数量是要换出的张数。点下去会先确认。</p>
        </FoldPart>
        <FoldPart title="探索">
          <form class="lock-row" @submit.prevent="runLab50(lab50Count).catch((e) => showErr(e.message))">
            <span class="switch">实验室探索50连</span>
            <span class="card-have">实验卡 {{ resText(cards.lab) }}</span>
            <label>次数<input v-model="lab50Count" class="mins" inputmode="numeric" required /></label>
            <button type="submit">探索</button>
          </form>
          <form class="lock-row" @submit.prevent="runLab10(lab10Count).catch((e) => showErr(e.message))">
            <span class="switch">实验室探索10连</span>
            <span class="card-have">实验卡 {{ resText(cards.lab) }}</span>
            <label>次数<input v-model="lab10Count" class="mins" inputmode="numeric" required /></label>
            <button type="submit">探索</button>
          </form>
          <form class="lock-row" @submit.prevent="runPlant50(plant50Count).catch((e) => showErr(e.message))">
            <span class="switch">工厂探索50连</span>
            <span class="card-have">工厂探索卡 {{ resText(cards.plant) }}</span>
            <label>次数<input v-model="plant50Count" class="mins" inputmode="numeric" required /></label>
            <button type="submit">探索</button>
          </form>
          <form class="lock-row" @submit.prevent="runAuto50(auto50Count).catch((e) => showErr(e.message))">
            <span class="switch">自动化探索50连</span>
            <span class="card-have">自动化探索卡 {{ resText(cards.auto) }}</span>
            <label>次数<input v-model="auto50Count" class="mins" inputmode="numeric" required /></label>
            <button type="submit">探索</button>
          </form>
          <p v-if="err && errAt === 'base' && err.includes('数量不足')" class="err">{{ err }}</p>
          <p class="muted">50 连一次用 50 张卡，10 连一次用 10 张。卡不够会提示数量不足。点下去会先确认。</p>
        </FoldPart>
      </details>
      <details class="campaign-box">
        <summary>兵种制造</summary>
        <div class="item-part">
          <h3>兵营</h3>
          <p>当前爆破兵 {{ blast === null || blast === undefined ? "还没读到" : blast }}</p>
          <form class="lock-row" @submit.prevent="runBlast(count).catch((e) => showErr(e.message))">
            <span class="switch">爆破兵制造</span>
            <label>数量<input v-model="count" class="mins" inputmode="numeric" required /></label>
            <button type="submit">开始制造</button>
          </form>
          <p class="muted">按这个数量制造。只在不用勋章时加速。数量 1 到 399。</p>
        </div>
        <div class="item-part">
          <h3>战车工厂</h3>
          <form class="lock-row" @submit.prevent="runFactory('12', aaCount).catch((e) => showErr(e.message))">
            <span class="switch">防空车制造</span>
            <label>数量<input v-model="aaCount" class="mins" inputmode="numeric" required /></label>
            <button type="submit">开始制造</button>
          </form>
          <form class="lock-row" @submit.prevent="runFactory(army, factoryCount).catch((e) => showErr(e.message))">
            <span class="switch">其他战车</span>
            <label>兵种<input v-model="army" class="mins" inputmode="numeric" required /></label>
            <label>数量<input v-model="factoryCount" class="mins" inputmode="numeric" required /></label>
            <button type="submit">开始制造</button>
          </form>
          <p class="muted">防空车直接造。其他战车填兵种号，例如猛犸 45、T99 90。只在不用勋章时加速。数量 1 到 399。</p>
        </div>
      </details>
    </fieldset>
    <p v-if="note" class="muted">{{ note }}</p>
    <p v-if="err && errAt === 'base'" class="err">{{ err }}</p>
    <div class="recent-dock" :class="{ collapsed: !recentOpen }">
      <div class="recent-head">
        <h2>最近执行</h2>
        <button type="button" class="ghost recent-toggle" @click="recentOpen = !recentOpen">{{ recentOpen ? "向下收起" : "向上展开" }}</button>
      </div>
      <p v-if="!jobs.length" class="muted">还没有执行记录。</p>
      <div v-else ref="recentScroller" class="wide recent-scroll">
        <table class="daily-jobs">
          <thead>
            <tr><th>项目</th><th>状态</th><th>说明</th><th>北京时间</th></tr>
          </thead>
          <tbody>
            <tr v-for="it in jobs" :key="it.id">
              <td>{{ it.label }}</td>
              <td>{{ it.status }}<button v-if="it.status === '排队' || it.status === '正在做'" type="button" class="ghost" @click="cancelJob(it).catch((e) => showErr(e.message))">关停</button></td>
              <td class="reason"><JobGain :detail="it.detail" /></td>
              <td>{{ it.created_at || "—" }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>
  </section>
</template>
