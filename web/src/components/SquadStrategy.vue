<script setup>
import { computed, onMounted, ref, watch } from "vue";

const STRATEGY_MORALE = 500;
const HOPS_MIN = 1;
const HOPS_MAX = 2;
const CARD_CAP_DEFAULT = 100;
const CARD_CAP_MIN = 0;
const CARD_CAP_MAX = 999;

const props = defineProps({
  squad: { type: Object, default: null },
  showErr: { type: Function, default: null },
});

const prioOfficer = ref(false);
const prioVip = ref(false);
const officerOnly = ref(false);
const moraleSupply = ref(true);
const retreat = ref(false);
const retreatHops = ref(String(HOPS_MIN));
const cardMax = ref(String(CARD_CAP_DEFAULT));
const note = ref("");
const busy = ref(false);
const whoId = ref(0);

const lead = computed(() => !!(props.squad && props.squad.self));
const members = computed(() => ((props.squad && props.squad.roster) || [])
  .filter((m) => m.state === "in"));
const whoName = computed(() => {
  const row = members.value.find((m) => Number(m.id || m.user_id) === Number(whoId.value));
  return (row && row.username) || "";
});

function apply(data) {
  prioOfficer.value = !!data.prio_officer;
  prioVip.value = !!data.prio_vip;
  officerOnly.value = !!data.officer_only;
  retreat.value = !!data.retreat;
  moraleSupply.value = !retreat.value;
  const hops = Number(data.retreat_hops) || HOPS_MIN;
  retreatHops.value = String(hops < HOPS_MIN || hops > HOPS_MAX ? HOPS_MIN : hops);
  const cap = Number(data.card_max);
  cardMax.value = String(Number.isFinite(cap) && cap >= CARD_CAP_MIN && cap <= CARD_CAP_MAX ? cap : CARD_CAP_DEFAULT);
}

function strategyUrl() {
  const id = Number(whoId.value) || 0;
  return id ? `/api/desk/strategy?user_id=${id}` : "/api/desk/strategy";
}

async function load() {
  const r = await fetch(strategyUrl(), { credentials: "same-origin" });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(data.error || "请求失败");
  apply(data);
}

async function save(preset) {
  if (busy.value) return;
  busy.value = true;
  note.value = "";
  try {
    const body = preset ? { preset, card_max: cardMax.value } : {
      prio_officer: prioOfficer.value,
      prio_vip: prioVip.value,
      officer_only: officerOnly.value,
      morale_supply: moraleSupply.value,
      retreat: retreat.value,
      retreat_hops: retreatHops.value,
      card_max: cardMax.value,
    };
    if (whoId.value) body.user_id = Number(whoId.value);
    const r = await fetch("/api/desk/strategy", {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    const data = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(data.error || "请求失败");
    apply(data.strategy || {});
    note.value = "已保存";
  } catch (e) {
    if (props.showErr) props.showErr(e.message);
  } finally {
    busy.value = false;
  }
}

function pickSupply() {
  moraleSupply.value = true;
  retreat.value = false;
}

function pickRetreat() {
  retreat.value = true;
  moraleSupply.value = false;
}

function pickWho(id) {
  whoId.value = Number(id) || 0;
  note.value = "";
  load().catch((e) => { if (props.showErr) props.showErr(e.message); });
}

watch(() => props.squad && props.squad.team_id, () => {
  whoId.value = 0;
  load().catch((e) => { if (props.showErr) props.showErr(e.message); });
});

onMounted(() => {
  load().catch((e) => { if (props.showErr) props.showErr(e.message); });
});
</script>

<template>
  <section class="desk-hits squad-strategy" aria-label="攻打策略">
    <div class="squad-head">
      <h3 class="squad-title">攻打策略</h3>
      <p class="muted squad-meta">每个号一份。指挥者可以给成员配，成员也可以配自己的。官员就是卫队，判定仍看官职大于 0。VIP 不是卫队。</p>
    </div>
    <form v-if="lead && members.length" class="lock-row" @submit.prevent>
      <span class="switch">成员</span>
      <label class="choice">
        <input type="radio" :checked="!whoId" @change="pickWho(0)" />自己
      </label>
      <label v-for="m in members.filter((row) => !row.organizer)" :key="m.id || m.user_id" class="choice">
        <input type="radio" :checked="Number(whoId) === Number(m.id || m.user_id)" @change="pickWho(m.id || m.user_id)" />{{ m.username }}
      </label>
    </form>
    <p v-if="lead && whoName" class="muted">正在改 {{ whoName }} 的策略。</p>
    <form class="lock-row" @submit.prevent="save()">
      <span class="switch">优先类型</span>
      <label class="choice"><input type="checkbox" v-model="prioOfficer" />卫队</label>
      <label class="choice"><input type="checkbox" v-model="prioVip" />VIP</label>
    </form>
    <form class="lock-row" @submit.prevent="save()">
      <span class="switch">专门打官员/卫队</span>
      <label class="choice"><input type="checkbox" v-model="officerOnly" />只打官职大于 0 的卫队</label>
    </form>
    <p>
      <button type="button" :disabled="busy" @click="save('officer_guard')">一键专门打官员/卫队</button>
    </p>
    <form class="lock-row" @submit.prevent="save()">
      <span class="switch">撤退</span>
      <label class="choice"><input type="radio" :checked="moraleSupply" @change="pickSupply" />士气低于 {{ STRATEGY_MORALE }} 时补士气</label>
      <label class="choice"><input type="radio" :checked="retreat" @change="pickRetreat" />撤退</label>
      <label v-if="retreat">座数
        <select v-model="retreatHops">
          <option value="1">1</option>
          <option value="2">2</option>
        </select>
      </label>
    </form>
    <form class="lock-row" @submit.prevent="save()">
      <span class="switch">恢复卡上限</span>
      <label>最多
        <input v-model="cardMax" class="mins" inputmode="numeric" autocomplete="off" />
      </label>
      <span class="muted">张。40003 和 40004 都算进这个上限。</span>
    </form>
    <p class="muted">地图攻打和打开后的清城都按这个号这一套。士气低于 {{ STRATEGY_MORALE }} 时，补士气就开原来的恢复卡。选撤退就退 1 到 2 座城。两种只走一种。被打回首都后仍按这个号自己的策略补士气或行动力，再继续进攻，恢复卡用到这个号配置的上限就停。</p>
    <p>
      <button type="button" :disabled="busy" @click="save()">保存</button>
      <span v-if="note" class="muted">{{ note }}</span>
    </p>
  </section>
</template>
