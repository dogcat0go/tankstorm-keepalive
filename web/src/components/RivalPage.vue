<script setup>
import { computed, ref } from "vue";
import BattleReport from "./BattleReport.vue";
import PagedTable from "./PagedTable.vue";

const props = defineProps({
  title: { type: String, required: true },
  home: { type: String, default: "" },
  help: { type: String, default: "" },
  board: { type: Object, default: () => ({}) },
  job: { type: Object, default: null },
  run: { type: Function, required: true },
  cancelJob: { type: Function, required: true },
  showErr: { type: Function, required: true },
});

const query = ref("");

const board = computed(() => props.board || {});
const rows = computed(() => (Array.isArray(board.value.rows) ? board.value.rows : []));
const fights = computed(() => (Array.isArray(board.value.fights) ? board.value.fights : []));
const shown = computed(() => {
  const q = query.value.trim().toLowerCase();
  if (!q) return rows.value;
  return rows.value.filter((row) => String(row.name || "").toLowerCase().includes(q)
    || String(row.uid || "").includes(q));
});
const listKey = computed(() => rows.value.map((row) => row.rank + ":" + row.uid).join(",") + "\n" + query.value);
const loose = computed(() => {
  const battle = board.value.battle;
  if (!battle) return null;
  const first = fights.value[0];
  if (first && JSON.stringify(first.battle) === JSON.stringify(battle)) return null;
  return battle;
});
const note = computed(() => props.help || (
  "点刷新拉可挑战的人，按名次从高到低。写出名字。选一个人挑战，打完把结果写在上面。"
  + "这一场打成了就按打完后的名次再拉一次名单，赢了看到的是前面那一批人；没打成则名单不动。"
  + "对战能读出来时，和军事演习一样写出双方剩余坦克、血量和耗时，简易战报和深度解析默认收着。"
  + "打过的留在下面，最近 10 场。次数用完不发，不买次数。名单里没有的人不发。"
  + props.home
  + "日常里把剩余次数打完的那一项还在，这里是自己选一个人看这一场。"
));

function liveText(n) {
  if (n === null || n === undefined || n === "") return "还没读到";
  const num = Number(n);
  if (!Number.isFinite(num)) return "还没读到";
  return Math.trunc(num).toLocaleString("zh-CN");
}

function rankText(n) {
  if (n === null || n === undefined || n === "") return "还没读到";
  const num = Number(n);
  if (!Number.isFinite(num) || num < 0) return "还没读到";
  if (num === 0) return "第 1 名";
  return `第 ${Math.trunc(num)} 名`;
}

function canFight(row) {
  const left = Number(board.value.token);
  return !!(row && row.uid && Number.isFinite(left) && left > 0);
}
</script>

<template>
  <details class="campaign-box">
    <summary>{{ title }}</summary>
    <form class="lock-row" @submit.prevent="run().catch((e) => showErr(e.message))">
      <span class="switch">{{ title }}</span>
      <button type="submit">刷新名单</button>
      <label>查找<input v-model="query" placeholder="名字" /></label>
    </form>
    <p v-if="job && (job.status === '排队' || job.status === '正在做')">{{ job.status }} {{ job.detail }}<button type="button" class="ghost" @click="cancelJob(job).catch((e) => showErr(e.message))">关停</button></p>
    <p v-if="board.result">{{ board.result }}</p>
    <BattleReport v-if="loose" :battle="loose" />
    <p>名次 {{ rankText(board.rank) }} · 剩余次数 {{ liveText(board.token) }} · 积分 {{ liveText(board.score) }}</p>
    <p class="muted">{{ note }}</p>
    <p v-if="!rows.length" class="muted">还没有名单。点刷新名单。</p>
    <p v-else-if="!shown.length" class="muted">这个筛选下没有人</p>
    <PagedTable v-else :rows="shown" :reset-key="listKey" :row-key="(row) => row.rank + ':' + row.uid">
      <template #head>
        <th>名次</th><th>玩家</th><th>类型</th><th></th>
      </template>
      <template #row="{ row }">
        <td>{{ rankText(row.rank) }}</td>
        <td>{{ row.name || row.uid }}</td>
        <td>{{ row.npc ? "系统" : "玩家" }}</td>
        <td><button type="button" :disabled="!canFight(row)" @click="run(row).catch((e) => showErr(e.message))">挑战</button></td>
      </template>
    </PagedTable>
    <template v-for="fight in fights" :key="fight.uid + '-' + fight.at">
      <p class="wg-saved">{{ fight.name || fight.uid }}<template v-if="fight.rank >= 0"> · {{ rankText(fight.rank) }}</template></p>
      <p v-if="fight.at" class="muted">{{ fight.at }} · {{ fight.won ? "胜" : "负" }}</p>
      <BattleReport :battle="fight.battle" />
    </template>
  </details>
</template>
