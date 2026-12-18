<script setup>
import { computed, onMounted, ref, watch } from "vue";
import BattleReport from "../components/BattleReport.vue";

const props = defineProps({
  me: { type: Object, required: true },
  err: { type: String, default: "" },
  errAt: { type: String, default: "" },
  savePassword: { type: Function, required: true },
  loadFailLibrary: { type: Function, required: true },
  resetFailLibrary: { type: Function, required: true },
  loadRegions: { type: Function, required: true },
  saveRegion: { type: Function, required: true },
  loadWargameHistory: { type: Function, required: true },
  showErr: { type: Function, required: true },
});

const pane = ref("account");
const histPairs = ref([]);
const histNote = ref("");
const histReady = ref(false);

const currentPwd = ref("");
const nextPwd = ref("");
const againPwd = ref("");
const pwdNote = ref("");
const failCount = ref(0);
const failQq = ref("");
const failItems = ref([]);
const failUid = ref("");
const failName = ref("");
const failNote = ref("");
const failBusy = ref(false);
const failReady = ref(false);
const regions = ref([]);
const regionPick = ref("");
const regionNote = ref("");
const regionBusy = ref(false);
const regionReady = ref(false);

const PAGE = 10;
const histPage = ref(1);
const failPage = ref(1);
const failQuery = computed(() => failName.value.trim().toLowerCase());
const failShown = computed(() => {
  const q = failQuery.value;
  if (!q) return failItems.value;
  return failItems.value.filter((it) => String(it.name || "").toLowerCase().includes(q));
});
const histPages = computed(() => Math.max(1, Math.ceil(histPairs.value.length / PAGE)));
const histPageNo = computed(() => Math.min(histPage.value, histPages.value));
const histSlice = computed(() => {
  const start = (histPageNo.value - 1) * PAGE;
  return histPairs.value.slice(start, start + PAGE);
});
const failPages = computed(() => Math.max(1, Math.ceil(failShown.value.length / PAGE)));
const failPageNo = computed(() => Math.min(failPage.value, failPages.value));
const failSlice = computed(() => {
  const start = (failPageNo.value - 1) * PAGE;
  return failShown.value.slice(start, start + PAGE);
});
watch(failQuery, () => { failPage.value = 1; });

async function loadFail() {
  const data = await props.loadFailLibrary();
  failCount.value = Number(data.count) || 0;
  failQq.value = data.qq || "";
  failItems.value = data.items || [];
  failReady.value = true;
}

function failLabel(it) {
  const name = String((it && it.name) || "").trim();
  const uid = String((it && it.uid) || failUid.value || "").trim();
  return name ? `${name} ${uid}` : uid;
}

async function resetOne(it) {
  failNote.value = "";
  props.showErr("", "fail");
  if (!failQq.value) {
    props.showErr("还没有攻打 QQ，没有战败库", "fail");
    return;
  }
  const uid = String((it && it.uid) || failUid.value || "").trim();
  if (!/^\d{1,32}$/.test(uid)) {
    props.showErr("UID 要是数字", "fail");
    return;
  }
  const label = failLabel(it && it.uid ? it : { uid });
  if (!window.confirm(`从战败库去掉 ${label}？这个人可以再打。`)) return;
  failBusy.value = true;
  try {
    const data = await props.resetFailLibrary(uid);
    failNote.value = data.removed ? `已去掉 ${label}` : "战败库里没有这个人";
    failUid.value = "";
    await loadFail();
  } finally {
    failBusy.value = false;
  }
}

async function resetFail() {
  failNote.value = "";
  props.showErr("", "fail");
  if (!failQq.value) {
    props.showErr("还没有攻打 QQ，没有战败库", "fail");
    return;
  }
  const who = failCount.value ? `目前记了 ${failCount.value} 人。` : "";
  if (!window.confirm(`清空这个攻打号的战败库？${who}以前打不过的人会重新可以打。`)) return;
  failBusy.value = true;
  try {
    const data = await props.resetFailLibrary();
    const n = Number(data.removed) || 0;
    failNote.value = n ? `已清空 ${n} 人` : "战败库已经是空的";
    await loadFail();
  } finally {
    failBusy.value = false;
  }
}

async function loadRegions() {
  try {
    const data = await props.loadRegions();
    regions.value = data.items || [];
    const cur = Number(props.me.region) || 0;
    regionPick.value = regions.value.some((it) => it.id === cur) ? String(cur) : "";
  } finally {
    regionReady.value = true;
  }
}

async function switchRegion() {
  regionNote.value = "";
  props.showErr("", "region");
  const face = Number(regionPick.value);
  if (!regions.value.some((it) => it.id === face)) {
    props.showErr("这个区进不去", "region");
    return;
  }
  regionBusy.value = true;
  try {
    const data = await props.saveRegion(face);
    regionNote.value = `已改成 ${data.region}区`;
  } finally {
    regionBusy.value = false;
  }
}

onMounted(() => {
  loadRegions().catch((e) => props.showErr(e.message, "region"));
});

async function openFail() {
  pane.value = "fail";
  failReady.value = false;
  failNote.value = "";
  props.showErr("", "fail");
  try {
    await loadFail();
  } catch (e) {
    failReady.value = true;
    props.showErr(e.message, "fail");
  }
}

async function openHistory() {
  pane.value = "wargame";
  histReady.value = false;
  props.showErr("", "wargame");
  try {
    const data = await props.loadWargameHistory();
    histPairs.value = data.pairs || [];
    histNote.value = data.note || "";
    histPage.value = 1;
    histReady.value = true;
  } catch (e) {
    histReady.value = true;
    props.showErr(e.message, "wargame");
  }
}

async function submitPwd() {
  pwdNote.value = "";
  props.showErr("", "pwd");
  if (nextPwd.value !== againPwd.value) {
    props.showErr("两次输入的新密码不一样", "pwd");
    return;
  }
  await props.savePassword(currentPwd.value, nextPwd.value);
  currentPwd.value = "";
  nextPwd.value = "";
  againPwd.value = "";
  pwdNote.value = "已修改";
}
</script>

<template>
  <section>
    <h2>个人中心</h2>
    <nav class="profile-nav" aria-label="个人中心">
      <button type="button" class="ghost" :class="{ here: pane === 'account' }" @click="pane = 'account'">账号</button>
      <button type="button" class="ghost" :class="{ here: pane === 'wargame' }" @click="openHistory().catch((e) => showErr(e.message, 'wargame'))">军事演习历史记录</button>
      <button type="button" class="ghost" :class="{ here: pane === 'fail' }" @click="openFail().catch((e) => showErr(e.message, 'fail'))">战败库</button>
    </nav>
    <template v-if="pane === 'wargame'">
      <p v-if="!histReady" class="muted">正在看军事演习记录。</p>
      <p v-else-if="err && errAt === 'wargame'" class="err">{{ err }}</p>
      <p v-else-if="histNote" class="muted">{{ histNote }}</p>
      <template v-else-if="histPairs.length">
        <p class="muted">同一对保留最近 10 场简易战报。最近一场留下将领和参谋，点深度解析看。时间是北京时间。</p>
        <template v-for="pair in histSlice" :key="pair.uid">
          <p class="wg-saved">{{ pair.name || pair.uid }}</p>
          <template v-for="fight in pair.fights" :key="pair.uid + '-' + fight.id + '-' + fight.at">
            <p v-if="fight.at" class="muted">{{ fight.at }}</p>
            <BattleReport :battle="fight.battle" />
          </template>
        </template>
        <p v-if="histPages > 1" class="muted pager">
          <button type="button" class="ghost" :disabled="histPageNo <= 1" @click="histPage = histPageNo - 1">上一页</button>
          第 {{ histPageNo }} / {{ histPages }} 页，共 {{ histPairs.length }} 对
          <button type="button" class="ghost" :disabled="histPageNo >= histPages" @click="histPage = histPageNo + 1">下一页</button>
        </p>
      </template>
      <p v-else class="muted">还没有军事演习记录。</p>
    </template>
    <template v-else-if="pane === 'fail'">
      <p v-if="!failReady" class="muted">正在看战败库。</p>
      <template v-else>
        <p v-if="err && errAt === 'fail'" class="err">{{ err }}</p>
        <p v-if="!failQq && !(err && errAt === 'fail')" class="muted">还没有攻打 QQ，没有战败库。</p>
        <template v-if="failQq">
          <p class="muted">打不过的人按 UID 记在这个攻打号上，换一座城也还是这个人。清城和绕路都会避开他们。去掉这个 UID，或者整库清空，就可以再打。同一个攻打 QQ 绑了几个登录账号，用的是同一份。</p>
          <p v-if="failItems.length">目前记了 {{ failCount }} 人。</p>
          <p v-else class="muted">还没有战败记录。</p>
          <form class="fail-one" @submit.prevent="resetOne().catch((e) => showErr(e.message, 'fail'))">
            <label>UID
              <input v-model="failUid" inputmode="numeric" placeholder="要重新打的人" :disabled="failBusy" />
            </label>
            <button type="submit" :disabled="!failUid.trim() || failBusy">重置这个人</button>
          </form>
          <form v-if="failItems.length" class="filters" @submit.prevent>
            <label>名称
              <input v-model="failName" placeholder="筛选名称" :disabled="failBusy" />
            </label>
            <button v-if="failQuery" type="button" class="ghost" @click="failName = ''">清除</button>
          </form>
          <p v-if="failItems.length && !failShown.length" class="muted">没有这个名称。</p>
          <div v-for="it in failSlice" :key="it.uid" class="fail-rec">
            <p class="wg-saved">{{ it.name || it.uid }}</p>
            <p>
              <span v-if="it.name || it.at" class="muted"><template v-if="it.name">{{ it.uid }}</template><template v-if="it.name && it.at"> · </template>{{ it.at }}</span>
              <button type="button" class="ghost" :disabled="failBusy" @click="resetOne(it).catch((e) => showErr(e.message, 'fail'))">重置</button>
            </p>
          </div>
          <p v-if="failPages > 1" class="muted pager">
            <button type="button" class="ghost" :disabled="failPageNo <= 1" @click="failPage = failPageNo - 1">上一页</button>
            第 {{ failPageNo }} / {{ failPages }} 页，共 {{ failShown.length }} 人
            <button type="button" class="ghost" :disabled="failPageNo >= failPages" @click="failPage = failPageNo + 1">下一页</button>
          </p>
          <p>
            <button type="button" class="ghost" :disabled="failBusy" @click="resetFail().catch((e) => showErr(e.message, 'fail'))">清空全部</button>
            <span v-if="failNote" class="muted">{{ failNote }}</span>
          </p>
        </template>
      </template>
    </template>
    <template v-else>
    <p>
      {{ me.username }} · {{ me.tier || "初级" }}<template v-if="me.expires_at"> · 有效期至 {{ me.expires_at }}</template>
    </p>
    <p>区服：<template v-if="me.region">{{ me.region }}区</template><template v-else>还没识别</template></p>
    <p class="muted">攻打号登录游戏后，从游戏链接里自动识别。目前只有 1 区支持订阅敌方。</p>
    <p v-if="!regionReady" class="muted">正在看区服。</p>
    <form v-else-if="regions.length" class="stack" @submit.prevent="switchRegion().catch((e) => showErr(e.message, 'region'))">
      <label>换到
        <select v-model="regionPick" :disabled="regionBusy" required>
          <option value="" disabled>选择区服</option>
          <option v-for="it in regions" :key="it.id" :value="String(it.id)">{{ it.id }}区</option>
        </select>
      </label>
      <button type="submit" :disabled="regionBusy || !regionPick || Number(regionPick) === Number(me.region || 0)">切换</button>
      <span v-if="regionNote" class="muted">{{ regionNote }}</span>
    </form>
    <p v-else class="muted">还没有区服列表，不能切换。</p>
    <p v-if="regions.length" class="muted">已经连着的话，这次不断开，下次重连才进新区服。</p>
    <p v-if="err && errAt === 'region'" class="err">{{ err }}</p>
    <p>今天拒绝超级强攻 {{ me.storm_day ?? 0 }} 次</p>
    <h3>修改密码</h3>
    <form class="stack" @submit.prevent="submitPwd().catch((e) => showErr(e.message, 'pwd'))">
      <label>当前密码
        <input v-model="currentPwd" type="password" autocomplete="current-password" required />
      </label>
      <label>新密码
        <input v-model="nextPwd" type="password" autocomplete="new-password" required />
      </label>
      <label>再输入一次
        <input v-model="againPwd" type="password" autocomplete="new-password" required />
      </label>
      <button type="submit">修改</button>
      <span v-if="pwdNote" class="muted">{{ pwdNote }}</span>
      <span v-if="err && errAt === 'pwd'" class="err">{{ err }}</span>
    </form>
    <p class="muted">改完之后这次登录还在。别处登录的要重新登录。</p>
    </template>
  </section>
</template>
