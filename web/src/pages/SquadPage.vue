<script setup>
import { onMounted, onUnmounted, ref, watch } from "vue";
import SquadPanel from "../components/SquadPanel.vue";
import SquadMap from "../components/SquadMap.vue";
import SquadStrategy from "../components/SquadStrategy.vue";

const props = defineProps({
  squad: { type: Object, default: null },
  busy: { type: Boolean, default: false },
  renameSquad: { type: Function, default: null },
  inviteMember: { type: Function, default: null },
  kickMember: { type: Function, default: null },
  setTask: { type: Function, default: null },
  pauseMember: { type: Function, default: null },
  answer: { type: Function, default: null },
  createSquad: { type: Function, default: null },
  dropSquad: { type: Function, default: null },
  handoffSquad: { type: Function, default: null },
  showErr: { type: Function, default: null },
  err: { type: String, default: "" },
  errAt: { type: String, default: "" },
});

const hits = ref([]);
const hitTotal = ref(0);
const hitPage = ref(1);
const hitPages = ref(1);
const hitWho = ref("");
const hitResult = ref("");
const hitQ = ref("");
const preempt = ref("");
const setup = ref(null);
let hitTimer = 0;
let hitBusy = false;
let noticeTimer = 0;

const joined = () => !!(props.squad && props.squad.state === "in");

async function loadHits() {
  if (!joined() || hitBusy) {
    if (!joined()) {
      hits.value = [];
      hitTotal.value = 0;
      hitPages.value = 1;
    }
    return;
  }
  hitBusy = true;
  try {
    const q = new URLSearchParams({
      page: String(hitPage.value),
      who: hitWho.value.trim(),
      result: hitResult.value,
      q: hitQ.value.trim(),
    });
    const r = await fetch("/api/desk/hits?" + q.toString(), { credentials: "same-origin" });
    const data = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(data.error || "请求失败");
    hits.value = data.items || [];
    hitTotal.value = data.total || 0;
    hitPage.value = data.page || 1;
    hitPages.value = data.pages || 1;
  } catch (e) {
    if (props.showErr) props.showErr(e.message);
  } finally {
    hitBusy = false;
  }
}

watch(() => props.squad && props.squad.team_id, () => {
  hitPage.value = 1;
  loadHits().catch(() => {});
  loadSetup().catch(() => {});
});
watch([hitWho, hitResult, hitQ], () => {
  hitPage.value = 1;
});

async function loadSetup() {
  if (props.squad) {
    setup.value = null;
    return;
  }
  try {
    const r = await fetch("/api/desk/setup", { credentials: "same-origin" });
    const data = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(data.error || "请求失败");
    setup.value = data;
  } catch (e) {
    if (props.showErr) props.showErr(e.message);
  }
}

async function loadNotice() {
  if (!joined() || (props.squad && props.squad.self)) return;
  try {
    const r = await fetch("/api/desk/notice", { credentials: "same-origin" });
    const data = await r.json().catch(() => ({}));
    if (!r.ok) return;
    if (data.text) preempt.value = data.text;
  } catch (e) {
    /* 提示取不到时下次再看 */
  }
}

onMounted(() => {
  loadHits().catch(() => {});
  loadNotice().catch(() => {});
  loadSetup().catch(() => {});
  hitTimer = setInterval(() => { loadHits().catch(() => {}); }, 2000);
  noticeTimer = setInterval(() => { loadNotice().catch(() => {}); }, 2000);
});
onUnmounted(() => {
  clearInterval(hitTimer);
  clearInterval(noticeTimer);
});
</script>

<template>
  <section>
    <h2>国战组队</h2>
    <p v-if="err && errAt === 'squad'" class="err">{{ err }}</p>
    <SquadPanel
      :squad="squad"
      :lead="!!(squad && squad.self)"
      :idle="!squad"
      :busy="busy"
      :rename-squad="renameSquad"
      :invite-member="inviteMember"
      :kick-member="kickMember"
      :set-task="setTask"
      :pause-member="pauseMember"
      :answer="answer"
      :create-squad="createSquad"
      :drop-squad="dropSquad"
      :handoff-squad="handoffSquad"
      :setup="setup"
      :show-err="showErr"
    />
    <SquadMap
      v-if="squad && squad.state === 'in'"
      :lead="!!squad.self"
      :show-err="showErr"
    />
    <SquadStrategy
      v-if="squad && squad.state === 'in'"
      :squad="squad"
      :show-err="showErr"
    />
    <section v-if="squad && squad.state === 'in'" class="desk-hits" aria-label="攻打状态">
      <div class="squad-head">
        <h3 class="squad-title">攻打状态</h3>
        <p class="muted squad-meta">最近 50 条，{{ hitTotal }} 条在当前筛选里</p>
      </div>
      <form class="lock-row" @submit.prevent="hitPage = 1; loadHits()">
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
        <button type="button" class="ghost" :disabled="hitPage <= 1" @click="hitPage -= 1; loadHits()">上一页</button>
        第 {{ hitPage }} / {{ hitPages }} 页
        <button type="button" class="ghost" :disabled="hitPage >= hitPages" @click="hitPage += 1; loadHits()">下一页</button>
      </p>
    </section>
    <div v-if="preempt" class="modal" @click.self="preempt = ''">
      <div class="modal-card" role="dialog" aria-modal="true" aria-labelledby="preempt-title">
        <h2 id="preempt-title">指挥者已接管</h2>
        <p>{{ preempt }}</p>
        <button type="button" @click="preempt = ''">知道了</button>
      </div>
    </div>
  </section>
</template>
