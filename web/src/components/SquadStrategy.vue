<script setup>
import { onMounted, ref } from "vue";

const STRATEGY_MORALE = 500;
const HOPS_MIN = 1;
const HOPS_MAX = 2;

const props = defineProps({
  showErr: { type: Function, default: null },
});

const prioOfficer = ref(false);
const prioVip = ref(false);
const officerOnly = ref(false);
const moraleSupply = ref(true);
const retreat = ref(false);
const retreatHops = ref(String(HOPS_MIN));
const note = ref("");
const busy = ref(false);

function apply(data) {
  prioOfficer.value = !!data.prio_officer;
  prioVip.value = !!data.prio_vip;
  officerOnly.value = !!data.officer_only;
  retreat.value = !!data.retreat;
  moraleSupply.value = !retreat.value;
  const hops = Number(data.retreat_hops) || HOPS_MIN;
  retreatHops.value = String(hops < HOPS_MIN || hops > HOPS_MAX ? HOPS_MIN : hops);
}

async function load() {
  const r = await fetch("/api/desk/strategy", { credentials: "same-origin" });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(data.error || "请求失败");
  apply(data);
}

async function save(preset) {
  if (busy.value) return;
  busy.value = true;
  note.value = "";
  try {
    const body = preset ? { preset } : {
      prio_officer: prioOfficer.value,
      prio_vip: prioVip.value,
      officer_only: officerOnly.value,
      morale_supply: moraleSupply.value,
      retreat: retreat.value,
      retreat_hops: retreatHops.value,
    };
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

onMounted(() => {
  load().catch((e) => { if (props.showErr) props.showErr(e.message); });
});
</script>

<template>
  <section class="desk-hits squad-strategy" aria-label="攻打策略">
    <div class="squad-head">
      <h3 class="squad-title">攻打策略</h3>
      <p class="muted squad-meta">只改这个号自己的。官员就是卫队，判定仍看官职大于 0。VIP 不是卫队。</p>
    </div>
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
    <p class="muted">士气低于 {{ STRATEGY_MORALE }} 时，补士气就开原来的恢复卡。选撤退就退 1 到 2 座城。两种只走一种。</p>
    <p>
      <button type="button" :disabled="busy" @click="save()">保存</button>
      <span v-if="note" class="muted">{{ note }}</span>
    </p>
  </section>
</template>
