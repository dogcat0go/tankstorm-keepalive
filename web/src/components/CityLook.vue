<script setup>
import { computed, ref, watch } from "vue";

const LOOK_PAGE_SIZE = 15;
const SELF_NONE = 0;

const props = defineProps({
  city: { type: Object, default: null },
  members: { type: Array, default: () => [] },
  countryId: { type: Number, default: 0 },
  asked: { type: Number, default: 0 },
  busy: { type: Boolean, default: false },
  together: { type: Boolean, default: false },
  assign: { type: Boolean, default: false },
  clear: { type: Boolean, default: false },
  selfId: { type: Number, default: 0 },
  pickOp: { type: String, default: "" },
});

const emit = defineEmits(["close", "page", "hit", "clear", "pick"]);
const lookPage = ref(0);
const pickFor = ref(null);
const picking = computed(() => !!(pickFor.value || props.pickOp));

watch(() => props.city && props.city.id, () => { lookPage.value = 0; pickFor.value = null; });

const looks = computed(() => {
  const rows = [];
  for (const a of props.members || []) {
    const look = a.look || {};
    if (look.city) rows.push({ who: a, look });
  }
  return rows;
});
const shownLook = computed(() => {
  const cityId = props.city ? props.city.id : 0;
  const rows = looks.value.filter((row) => row.look.city === cityId);
  const selfId = Number(props.selfId) || SELF_NONE;
  if (selfId) {
    return rows.find((row) => Number(row.who.id) === selfId && Number(row.look.page) === lookPage.value)
      || rows.find((row) => Number(row.who.id) === selfId)
      || null;
  }
  return rows.find((row) => Number(row.look.page) === lookPage.value) || rows[0] || null;
});
const lookBag = computed(() => (shownLook.value && shownLook.value.look) || null);
const lookLocal = computed(() => {
  const look = lookBag.value;
  return !!(look && look.page == null && (look.players || []).length > LOOK_PAGE_SIZE);
});
const lookRows = computed(() => {
  const look = lookBag.value;
  if (!look) return [];
  const all = look.players || [];
  if (look.page == null) return all.slice(lookPage.value * LOOK_PAGE_SIZE, lookPage.value * LOOK_PAGE_SIZE + LOOK_PAGE_SIZE);
  if (Number(look.page) !== lookPage.value) return [];
  return all.slice(0, LOOK_PAGE_SIZE);
});
const lookPages = computed(() => {
  const look = lookBag.value;
  if (!look) return 0;
  if (look.page == null) return Math.max(1, Math.ceil((look.players || []).length / LOOK_PAGE_SIZE));
  if (look.count == null) return 0;
  return Math.max(1, Math.ceil(Number(look.count) / LOOK_PAGE_SIZE));
});
const lookWaiting = computed(() => {
  if (!props.city) return false;
  const look = lookBag.value;
  if (!look) return props.asked === props.city.id;
  if (look.page == null) return false;
  return Number(look.page) !== lookPage.value;
});
const lookNext = computed(() => {
  const look = lookBag.value;
  if (!look || lookWaiting.value) return false;
  if (look.page == null) return (lookPage.value + 1) * LOOK_PAGE_SIZE < (look.players || []).length;
  if (lookPages.value) return lookPage.value + 1 < lookPages.value;
  return !!look.full;
});
const opening = computed(() => {
  const look = lookBag.value;
  if (!props.city || (look && !lookWaiting.value)) return "";
  const id = String(props.city.id);
  const selfId = Number(props.selfId) || SELF_NONE;
  for (const a of props.members || []) {
    if (selfId && Number(a.id) !== selfId) continue;
    const note = a.desk_note || "";
    if (note.includes("打开") && note.includes(id)) return note;
  }
  return "";
});
const pickRows = computed(() => (props.members || []).map((m) => ({ ...m, skip: skipWhy(m) })));

function sideOf(p) {
  const mine = Number(props.countryId) || 0;
  const side = Number(p.country) || 0;
  if (!mine || !side) return "";
  return side === mine ? "己方" : "敌方";
}

function skipWhy(m) {
  if (!m) return "成员不对";
  if (m.state === "out") return "已退出，跳过";
  if (m.state !== "in") return "等待加入，跳过";
  const mine = Number(props.countryId) || 0;
  const side = Number(m.country) || 0;
  if (mine && side && side !== mine) {
    return `国家是${m.country_name || side}，和编队不是一个国家，跳过`;
  }
  if (!m.online) return "攻打没在跑，不能操作";
  if (String(m.presence || "").includes("暂停")) return "攻打暂停着，先点继续";
  return "";
}

function turnLook(step) {
  if (props.busy) return;
  const next = lookPage.value + step;
  if (next < 0) return;
  if (lookLocal.value) {
    if (next >= lookPages.value) return;
    lookPage.value = next;
    return;
  }
  if (step > 0 && !lookNext.value) return;
  lookPage.value = next;
  emit("page", next);
}

function hit(p, together) {
  if (props.assign && !together) {
    pickFor.value = p;
    return;
  }
  emit("hit", p, together);
}

function pickWho(m) {
  if (props.busy || !picking.value || !m || skipWhy(m)) return;
  if (props.pickOp) {
    emit("pick", m.id);
    return;
  }
  const p = pickFor.value;
  pickFor.value = null;
  emit("hit", p, false, m.id);
}
</script>

<template>
  <div
    v-if="city"
    class="desk-pop"
    role="dialog"
    :aria-label="picking ? '选一名队员' : '城里的人'"
    @pointerdown.stop
    @wheel.stop>
    <div class="desk-pop-head">
      <h3>{{ picking ? "选一名队员" : "打开 " + city.name }}</h3>
      <div class="desk-pop-actions">
        <button v-if="clear && !picking" type="button" :disabled="busy" @click="emit('clear')">清城</button>
        <button v-if="picking" type="button" class="ghost" @click="pickOp ? emit('close') : (pickFor = null)">返回</button>
        <button v-else type="button" class="ghost" @click="emit('close')">关闭</button>
      </div>
    </div>
    <template v-if="picking">
      <p class="muted">{{ pickOp === "move" ? ("让谁移动到 " + city.name + "？指挥者自己也可以选。") : (pickOp === "attack" ? ("让谁攻打 " + city.name + "？指挥者自己也可以选。空城会占领。") : ("让谁单人进攻 " + (pickFor.name || pickFor.uid) + "？指挥者自己也可以选。")) }}</p>
      <div class="desk-pop-body desk-call">
        <div v-for="m in pickRows" :key="m.id" class="desk-member">
          <button type="button" :disabled="busy || !!m.skip" @click="pickWho(m)">
            {{ m.username || "成员" }}{{ m.organizer ? " · 指挥者" : "" }}
          </button>
          <span class="muted">{{ m.skip || ((m.presence || (m.online ? "在线" : "离线")) + (m.here ? " · " + m.here : "")) }}</span>
        </div>
      </div>
    </template>
    <template v-else>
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
                <button type="button" :disabled="busy || !p.uid" @click="hit(p, false)">单人进攻</button>
                <button v-if="together" type="button" :disabled="busy || !p.uid" @click="hit(p, true)">一起进攻</button>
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
    </template>
  </div>
</template>
