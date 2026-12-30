<script setup>
import { computed, ref, watch } from "vue";

const attackCity = defineModel("attackCity", { type: String, required: true });
const attackUid = defineModel("attackUid", { type: String, required: true });
const cardMax = defineModel("cardMax", { type: String, required: true });
const attackAdvanced = defineModel("attackAdvanced", { type: Boolean, required: true });
const clearMode = defineModel("clearMode", { type: String, required: true });
const clearFrom = defineModel("clearFrom", { type: String, required: true });
const clearTo = defineModel("clearTo", { type: String, required: true });
const clearWait = defineModel("clearWait", { type: String, required: true });
const clearRetreatMode = defineModel("clearRetreatMode", { type: String, required: true });
const clearRetreatHops = defineModel("clearRetreatHops", { type: String, required: true });
const clearRetreatCity = defineModel("clearRetreatCity", { type: String, required: true });
const clearRetreatFail = defineModel("clearRetreatFail", { type: Boolean, required: true });
const awayMorale = defineModel("awayMorale", { type: String, required: true });
const apCardLine = defineModel("apCardLine", { type: String, required: true });
const prioUid = defineModel("prioUid", { type: String, required: true });
const prioRank = defineModel("prioRank", { type: String, required: true });
const prioVip = defineModel("prioVip", { type: Boolean, required: true });
const prioOfficer = defineModel("prioOfficer", { type: Boolean, required: true });
const officerOnly = defineModel("officerOnly", { type: Boolean, required: true });
const moveCity = defineModel("moveCity", { type: String, required: true });
const clearRows = defineModel("clearRows", { type: Array, required: true });

const props = defineProps({
  me: { type: Object, required: true },
  proc: { type: Object, default: null },
  cities: { type: Array, required: true },
  orders: { type: Array, required: true },
  storms: { type: Array, required: true },
  cityCounts: { type: Array, required: true },
  err: { type: String, default: "" },
  errAt: { type: String, default: "" },
  clearNote: { type: String, default: "" },
  clearRetryText: { type: String, default: "" },
  prioShown: { type: Array, required: true },
  cityLabel: { type: Function, required: true },
  hereText: { type: Function, required: true },
  cityText: { type: Function, required: true },
  addOrder: { type: Function, required: true },
  claimBlueprint: { type: Function, required: true },
  saveClearPlan: { type: Function, required: true },
  addPriority: { type: Function, required: true },
  moveToCity: { type: Function, required: true },
  cancelOrder: { type: Function, required: true },
  beatText: { type: Function, required: true },
  orderCity: { type: Function, required: true },
  orderUid: { type: Function, required: true },
  orderStatus: { type: Function, required: true },
  orderOpen: { type: Function, required: true },
  holdCell: { type: Function, required: true },
  showErr: { type: Function, required: true },
});

function dropPriority(uid) {
  clearRows.value = clearRows.value.filter((item) => item.uid !== uid);
}

const prioPage = ref(1);
const PRIO_SIZE = 10;
const prioPages = computed(() => Math.max(1, Math.ceil(props.prioShown.length / PRIO_SIZE)));
const prioPageNo = computed(() => Math.min(prioPage.value, prioPages.value));
const prioSlice = computed(() => {
  const start = (prioPageNo.value - 1) * PRIO_SIZE;
  return props.prioShown.slice(start, start + PRIO_SIZE);
});
watch(() => props.prioShown.length, (n, prev) => {
  if (n > (prev || 0)) prioPage.value = Math.max(1, Math.ceil(n / PRIO_SIZE));
});

const attackCities = computed(() =>
  props.cities
    .filter((c) => !/魔多|摩多/.test(c.name || ""))
    .sort((a, b) =>
      String(a.name || "").localeCompare(String(b.name || ""), "zh-CN")
      || Number(a.id) - Number(b.id)));

function pinClearRetreat() {
  if (clearRetreatMode.value !== "hops" || String(clearRetreatCity.value) !== "0") return;
  const hit = props.cities.find((c) => c.name === "马奇诺");
  if (hit) clearRetreatCity.value = String(hit.id);
}

function fightingOrder() {
  return props.orders.find((it) => it.status === "running") || null;
}

function fightingLine(it) {
  if (!it) return "";
  const live = props.proc && String(props.proc.here || "").trim();
  const city = live || (it.kind === "modo" ? "" : props.orderCity(it));
  const bits = [];
  if (it.kind === "modo") {
    bits.push("正在打 " + props.orderUid(it));
    if (city) bits.push(city);
  } else if (String(it.name || "").trim() || String(it.uid || "").trim()) {
    bits.push("正在打 " + props.orderUid(it));
    if (city) bits.push(city);
  } else {
    bits.push("正在清 " + (city || "整座城"));
  }
  const reason = String(it.reason || "").trim();
  if (reason) bits.push(reason);
  return bits.join(" · ");
}
</script>

<template>
  <section>
    <h2>国战助手</h2>
    <p v-if="err && errAt === 'attack'" class="err">{{ err }}</p>
    <p v-if="!me.remote_attack" class="muted">当前是{{ me.tier || "初级" }}。打人和清城要中级或高级。刷摩多军团在日常任务。</p>
    <template v-if="me.remote_attack">
      <form class="lock-row" @submit.prevent="claimBlueprint().catch((e) => showErr(e.message))">
        <span class="switch">领取图纸奖励</span>
        <button type="submit" :disabled="!(proc && proc.keepalive)">领取</button>
      </form>
      <p class="muted">领取国战图纸奖励。要先挂机保活。</p>
      <form class="attack-row" @submit.prevent="addOrder()">
        <label>城市
          <select v-model="attackCity" required>
            <option value="" disabled>选择城市</option>
            <option v-for="c in attackCities" :key="c.id" :value="String(c.id)">{{ cityLabel(c) }}</option>
          </select>
        </label>
        <label>UID<input v-model="attackUid" inputmode="numeric" placeholder="留空则打整座城" /></label>
        <label>最多恢复卡<input v-model="cardMax" class="mins" inputmode="numeric" required /></label>
        <button type="submit" :disabled="!(proc && proc.keepalive)">提交攻打</button>
      </form>
      <p class="muted">提交攻打前要先挂机保活。全天候开着会一直在线，关掉则打完下线。</p>
      <p v-if="me.high_tier">
        <button type="button" class="ghost" @click="attackAdvanced = !attackAdvanced">{{ attackAdvanced ? "收起" : "高级配置" }}</button>
      </p>
      <div v-if="me.high_tier && attackAdvanced" class="advanced">
        <section class="adv-group">
          <h3>补给</h3>
          <p class="muted">出城前补士气，以及行动力不够时用哪张卡。</p>
          <form class="lock-row" @submit.prevent="saveClearPlan().catch((e) => showErr(e.message))">
            <span class="switch">城外补士气</span>
            <label>士气低于<input v-model="awayMorale" class="mins" inputmode="numeric" required /></label>
            <span>开一张国战恢复卡</span>
          </form>
          <p class="muted">人不在本国首都和相邻城、士气低于这个数时，开一张恢复卡。填 0 不补。</p>
          <form class="lock-row" @submit.prevent="saveClearPlan().catch((e) => showErr(e.message))">
            <span class="switch">行动力恢复卡</span>
            <label>士气高于<input v-model="apCardLine" class="mins" inputmode="numeric" required /></label>
            <span>优先用，只补行动力</span>
          </form>
          <p class="muted">士气高于这个数时，优先用只补行动力的恢复卡。默认 500。填 1030 就总是用国战恢复卡。</p>
        </section>
        <section class="adv-group">
          <h3>攻打周期</h3>
          <p class="muted">同一条清城隔多少分钟再来。</p>
          <form class="lock-row" @submit.prevent="saveClearPlan().catch((e) => showErr(e.message))">
            <span class="switch">空城再打</span>
            <label class="choice">分钟<input v-model="clearWait" class="mins" inputmode="numeric" required /></label>
            <span class="muted">0 表示打完、空了或清不完都结束</span>
            <span v-if="clearRetryText" class="muted">{{ clearRetryText }}</span>
          </form>
          <p class="muted">打完、没人或还剩打不过的人时，过上面的分钟再打同一条。城里没人就留在原地再等一轮。</p>
        </section>
        <section class="adv-group">
          <h3>撤退</h3>
          <p class="muted">清城打完后怎么走。和自动锁敌分开设置。</p>
          <form class="lock-row retreat-row" @submit.prevent="saveClearPlan().catch((e) => showErr(e.message))">
            <span class="switch">打完后退</span>
            <label class="choice"><input type="radio" value="off" v-model="clearRetreatMode" />不后退</label>
            <label class="choice"><input type="radio" value="hops" v-model="clearRetreatMode" @change="pinClearRetreat" />后退几座城</label>
            <label class="choice"><input type="radio" value="city" v-model="clearRetreatMode" />退到指定城市</label>
            <label v-if="clearRetreatMode === 'hops'">座数<input v-model="clearRetreatHops" class="mins" inputmode="numeric" required /></label>
            <label v-if="clearRetreatMode !== 'off'">{{ clearRetreatMode === 'hops' ? '朝向' : '退到' }}
              <select v-model="clearRetreatCity" :required="clearRetreatMode === 'city'">
                <option v-if="clearRetreatMode === 'city'" value="0" disabled>选择城市</option>
                <option v-if="clearRetreatMode === 'hops' && !cities.some((c) => c.name === '马奇诺')" value="0">马奇诺</option>
                <option v-for="c in cities" :key="'cr' + c.id" :value="String(c.id)">{{ cityLabel(c) }}</option>
              </select>
            </label>
            <label class="choice"><input type="checkbox" v-model="clearRetreatFail" />没打成也后退</label>
          </form>
          <p class="muted">打成了按上面的走法退。没打成要勾「没打成也后退」才退。回到首都或手动关停时不退。</p>
        </section>
        <section class="adv-group">
          <h3>优先攻打</h3>
          <p class="muted">先扫这些页、先打名单上的人。数字小的先打。清城仍会打完整座城。</p>
          <form class="lock-row" @submit.prevent="saveClearPlan().catch((e) => showErr(e.message))">
            <span class="switch">优先扫页</span>
            <label class="choice"><input type="radio" value="head" v-model="clearMode" />前5页</label>
            <label class="choice"><input type="radio" value="range" v-model="clearMode" />指定范围</label>
            <template v-if="clearMode === 'range'">
              <label>从<input v-model="clearFrom" class="mins" inputmode="numeric" required /></label>
              <label>到<input v-model="clearTo" class="mins" inputmode="numeric" required /></label>
            </template>
          </form>
          <form class="lock-row">
            <span class="switch">扫页方式</span>
            <span>一次看 10 页，打完再看后面</span>
          </form>
          <form class="lock-row" @submit.prevent="saveClearPlan().catch((e) => showErr(e.message))">
            <span class="switch">优先类型</span>
            <label class="choice"><input type="checkbox" v-model="prioVip" />VIP</label>
            <label class="choice"><input type="checkbox" v-model="prioOfficer" />官员</label>
          </form>
          <form class="lock-row" @submit.prevent="saveClearPlan().catch((e) => showErr(e.message))">
            <span class="switch">专门打官员</span>
            <label class="choice"><input type="checkbox" v-model="officerOnly" />只打官职大于 0 的人</label>
          </form>
          <form class="lock-row" @submit.prevent="addPriority().catch((e) => showErr(e.message))">
            <span class="switch">优先 UID</span>
            <label>UID<input v-model="prioUid" inputmode="numeric" /></label>
            <label>优先级<input v-model="prioRank" class="mins" inputmode="numeric" /></label>
            <button type="submit">添加</button>
          </form>
          <div v-for="(row, i) in prioSlice" :key="row.uid" class="prio-row">
            <span class="muted">{{ (prioPageNo - 1) * PRIO_SIZE + i + 1 }}</span>
            <span>{{ row.uid }}</span>
            <label>优先级<input v-model="row.rank" class="mins" inputmode="numeric" /></label>
            <button type="button" class="ghost" @click="dropPriority(row.uid)">删除</button>
          </div>
          <p v-if="prioPages > 1" class="muted pager">
            <button type="button" class="ghost" :disabled="prioPageNo <= 1" @click="prioPage = prioPageNo - 1">上一页</button>
            第 {{ prioPageNo }} / {{ prioPages }} 页
            <button type="button" class="ghost" :disabled="prioPageNo >= prioPages" @click="prioPage = prioPageNo + 1">下一页</button>
          </p>
          <p class="muted">只对清城。先打优先 UID、VIP、官员，再打其余的人。VIP 等级大于 0 算 VIP。官职大于 0 算官员。勾了专门打官员时只打官员。最多 50 个 UID。</p>
        </section>
        <form class="lock-row" @submit.prevent="saveClearPlan().catch((e) => showErr(e.message))">
          <button type="submit">保存</button>
          <span class="muted">{{ clearNote }}</span>
        </form>
        <p class="muted">最多恢复卡在上面的提交攻打里填写。</p>
      </div>
    </template>
    <p v-if="proc && proc.online" class="proc here-row">
      <span v-if="hereText(proc)">{{ hereText(proc) }}</span>
      <template v-if="me.remote_attack">
        <label class="choice">移动到
          <select v-model="moveCity">
            <option value="" disabled>选择城市</option>
            <option v-for="c in attackCities" :key="'mv' + c.id" :value="String(c.id)">{{ cityLabel(c) }}</option>
          </select>
        </label>
        <button type="button" @click="moveToCity().catch((e) => showErr(e.message))">移动</button>
        <span v-if="proc.move_note" class="muted">{{ proc.move_note }}</span>
      </template>
    </p>
    <div v-if="storms.length" class="storms">
      <p class="muted">今天拒绝的超级强攻</p>
      <p v-for="(s, i) in storms" :key="i">{{ s.at }} · {{ s.name }}</p>
    </div>
    <p class="muted">还没打完的订单列在下面。一个登录账号只绑一个攻打 QQ，绑上之后不能换。</p>
    <p v-if="fightingOrder()" class="now-fighting">
      <span class="k">正在攻打的敌人</span>{{ fightingLine(fightingOrder()) }}
    </p>
    <div class="orders" v-if="orders.length">
      <table>
        <thead>
          <tr><th>城市</th><th>名称</th><th>击退敌方数量</th><th>状态</th><th>说明</th><th>保活剩余倒计时</th><th>北京时间</th></tr>
        </thead>
        <tbody>
          <tr v-for="it in orders" :key="it.id">
            <td>{{ orderCity(it) }}</td>
            <td>{{ orderUid(it) }}</td>
            <td>{{ beatText(it) }}</td>
            <td>{{ orderStatus(it.status) }}<button v-if="orderOpen(it)" type="button" class="ghost" @click="cancelOrder(it).catch((e) => showErr(e.message))">关停</button></td>
            <td class="reason">{{ it.reason || "—" }}</td>
            <td>{{ holdCell(it) }}</td>
            <td>{{ it.created_at || "—" }}</td>
          </tr>
        </tbody>
      </table>
      <div class="order-cards">
        <article class="order-card" v-for="it in orders" :key="'c' + it.id" :class="{ fighting: it.status === 'running' }">
          <p><span class="k">名称</span>{{ orderUid(it) }}</p>
          <p><span class="k">状态</span>{{ orderStatus(it.status) }}</p>
          <p class="reason"><span class="k">说明</span>{{ it.reason || "—" }}</p>
          <p><span class="k">城市</span>{{ orderCity(it) }}</p>
          <p><span class="k">击退敌方数量</span>{{ beatText(it) }}</p>
          <p><span class="k">保活剩余倒计时</span>{{ holdCell(it) }}</p>
          <p><span class="k">北京时间</span>{{ it.created_at || "—" }}</p>
          <p v-if="orderOpen(it)"><button type="button" class="ghost" @click="cancelOrder(it).catch((e) => showErr(e.message))">关停</button></p>
        </article>
      </div>
    </div>
    <h2>城市人数</h2>
    <p class="muted">订阅过的城。人数是最近一次看到的玩家数量。</p>
    <p v-if="!cityCounts.length" class="muted">还没有订阅的城市。</p>
    <div v-else class="wide">
      <table>
        <thead>
          <tr><th>城市</th><th>人数</th><th>扫描时间</th></tr>
        </thead>
        <tbody>
          <tr v-for="it in cityCounts" :key="it.city_id">
            <td>{{ cityText(it) }}</td>
            <td>{{ it.user_cnt == null ? "—" : it.user_cnt }}</td>
            <td>{{ it.scanned_at || "—" }}</td>
          </tr>
        </tbody>
      </table>
    </div>
  </section>
</template>
