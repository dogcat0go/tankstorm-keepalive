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
      <p class="muted">国战里的图纸奖励。每打完一单国战助手，也会自动领一次。点下去会先确认。要这个号已经挂机保活。</p>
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
      <p class="muted">打完或打不过之后，全天候挂机开着就保持连接，可和自动锁敌一起用。有打不过的人挡路时会继续看路径，通了立刻接着打原来的订单。关掉全天候就打完下线。到了定时关闭也会下线。继续和提交攻打都要这个号已经挂机保活。没挂上就下单，游戏也登不进去。</p>
      <p v-if="me.high_tier">
        <button type="button" class="ghost" @click="attackAdvanced = !attackAdvanced">{{ attackAdvanced ? "收起" : "高级配置" }}</button>
      </p>
      <div v-if="me.high_tier && attackAdvanced" class="advanced">
        <section class="adv-group">
          <h3>补给</h3>
          <p class="muted">出城前补士气，以及行动力不够时用哪张卡。仍和清城配置一起保存。</p>
          <form class="lock-row" @submit.prevent="saveClearPlan().catch((e) => showErr(e.message))">
            <span class="switch">城外补士气</span>
            <label>士气低于<input v-model="awayMorale" class="mins" inputmode="numeric" required /></label>
            <span>开一张国战恢复卡</span>
          </form>
          <p class="muted">有国战订单时先看一次当前士气和所在城市。人不在本国首都，也不在和首都相邻的城里，士气低于这个数，就开一张恢复卡。填 0 不补。本国首都和相邻城里不走这一条，仍只用行动力补士气。</p>
          <form class="lock-row" @submit.prevent="saveClearPlan().catch((e) => showErr(e.message))">
            <span class="switch">行动力恢复卡</span>
            <label>士气高于<input v-model="apCardLine" class="mins" inputmode="numeric" required /></label>
            <span>优先用，只补行动力</span>
          </form>
          <p class="muted">行动力不够、要开恢复卡时看当前士气。高于这个数，优先用行动力恢复卡，只补行动力。不高于，或没读到士气，用国战恢复卡，行动力和士气一起补。默认 500。优先的那种背包里没有，就用另一种。填 1030 就总是用国战恢复卡。出城补士气、城外士气太低，仍只用国战恢复卡。</p>
        </section>
        <section class="adv-group">
          <h3>攻打周期</h3>
          <p class="muted">同一条清城什么时候再来。间隔就是现在的空城再打分钟。</p>
          <form class="lock-row" @submit.prevent="saveClearPlan().catch((e) => showErr(e.message))">
            <span class="switch">空城再打</span>
            <label class="choice">分钟<input v-model="clearWait" class="mins" inputmode="numeric" required /></label>
            <span class="muted">0 表示打完、空了或清不完都结束</span>
            <span v-if="clearRetryText" class="muted">{{ clearRetryText }}</span>
          </form>
          <p class="muted">这座城打完了、没人，或者还剩打不过的人时，过上面的分钟再启动同一条订单。再启动时先看目标城还有没有别人：还有人就出发继续打，城里没人就留在原地，按空城再等一轮。空城再打会先退，再按分钟回来打同一条。</p>
        </section>
        <section class="adv-group">
          <h3>撤退</h3>
          <p class="muted">这一轮打完之后怎么走。只对留空 UID 的清城，和自动锁敌各配各的。</p>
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
          <p class="muted">打成了按上面的走法退。没打成要打开「没打成也后退」才退。已经回到所在国首都、被打回去或手动关停时不退，也不会为了后退去开恢复卡。后退几座城是朝所选城市走这么远就停，不走进终点。退到指定城市是走进那座城，不打它。两种走法只能选一种。人已经在要退到的城里，就不再发移动。</p>
        </section>
        <section class="adv-group">
          <h3>优先攻打</h3>
          <p class="muted">优先攻打先扫哪些页、先打谁。数字小的先打，同一级按扫到的先后。清城会打完整座城，这段页数只决定先扫哪一段。</p>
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
            <span>一次扫 10 页，扫完再一起分析，打完再看后面 10 页</span>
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
          <p class="muted">只对留空 UID 的清城。先扫上面这段优先页，排出优先 UID、VIP、官员，打完再继续后面的页，直到整座城打完。勾了优先类型时，名单以外命中的人排在其他人前面。VIP 和官员都勾时按扫到的先后，打完再打其余的人。VIP 等级大于 0 算 VIP。国家官职大于 0 算官员。名单上没有对应数字的人排在这些类型后面。勾了专门打官员时，只打国家官职大于 0 的人，正在打队员的人仍先打。结束页不再拦住，整座城都没有官员就按没人处理。优先 UID 里不是官员的这一轮不打。最多 50 个 UID。</p>
        </section>
        <form class="lock-row" @submit.prevent="saveClearPlan().catch((e) => showErr(e.message))">
          <button type="submit">保存</button>
          <span class="muted">{{ clearNote }}</span>
        </form>
        <p class="muted">每一单的最多恢复卡仍写在上面的提交攻打里，不放进这四组。保存仍是现在这一份清城配置。</p>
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
    <p class="muted">每 2 秒刷新一次。每个攻打 QQ 各有一条线程，状态按 QQ 号分开。自动索敌同一座城可以排多个，不同的城最多两座。手动攻打和刷摩多各占一条名额，和这两座城合在一起最多两条。还没打完的都列在下面，正在打的排在最上面，打完的最多再显示三条。还没绑定的，按页面上方的步骤先扫码。点了登录，就挂机保活 180 分钟，连上之后可以接订单。一个登录账号只绑一个攻打 QQ，绑上之后不能换成另一个。同一个 QQ 可以绑给多个登录账号。</p>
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
    <p class="muted">订阅过的城。人数是最近一次扫描打开面板时的玩家数量，同一座城只列一行。</p>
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
