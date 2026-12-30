<script setup>
import { ElSwitch } from "element-plus";
import "element-plus/es/components/switch/style/css";

const cityId = defineModel("cityId", { type: String, required: true });
const uid = defineModel("uid", { type: String, required: true });
const lockCards = defineModel("lockCards", { type: String, required: true });
const retreatMode = defineModel("retreatMode", { type: String, required: true });
const retreatHops = defineModel("retreatHops", { type: String, required: true });
const retreatCity = defineModel("retreatCity", { type: String, required: true });
const retreatFail = defineModel("retreatFail", { type: Boolean, required: true });
const advanced = defineModel("advanced", { type: Boolean, required: true });

defineProps({
  me: { type: Object, required: true },
  cities: { type: Array, required: true },
  autoLock: { type: Boolean, default: false },
  err: { type: String, default: "" },
  errAt: { type: String, default: "" },
  lockNote: { type: String, default: "" },
  retreatNote: { type: String, default: "" },
  lockHint: { type: String, default: "" },
  items: { type: Array, required: true },
  citySubs: { type: Array, required: true },
  locking: { type: String, default: "" },
  cityLabel: { type: Function, required: true },
  addSub: { type: Function, required: true },
  saveAutoLock: { type: Function, required: true },
  saveLockCards: { type: Function, required: true },
  saveRetreat: { type: Function, required: true },
  lockOne: { type: Function, required: true },
  saveSkip: { type: Function, required: true },
  skipSwitching: { type: String, default: "" },
  removeSub: { type: Function, required: true },
  lockKey: { type: Function, required: true },
  isSubOpen: { type: Function, required: true },
  onSubToggle: { type: Function, required: true },
  statusOf: { type: Function, required: true },
  whenOf: { type: Function, required: true },
  cityText: { type: Function, required: true },
  showErr: { type: Function, required: true },
});
</script>

<template>
  <section>
    <h2>监控敌人</h2>
    <p class="muted">目前只有 1 区支持订阅敌方。</p>
    <p v-if="me.region && me.region !== 1" class="err">当前是 {{ me.region }} 区，还不能订阅。</p>
    <p v-if="err && errAt === 'watch'" class="err">{{ err }}</p>
    <form v-if="!me.region || me.region === 1" @submit.prevent="addSub().catch((e) => showErr(e.message))">
      <label>城市
        <select v-model="cityId" required>
          <option value="" disabled>选择城市</option>
          <option v-for="c in cities" :key="c.id" :value="String(c.id)">{{ cityLabel(c) }}</option>
        </select>
      </label>
      <label>用户 UID<input v-model="uid" inputmode="numeric" required /></label>
      <button type="submit">订阅</button>
    </form>
    <p v-if="!me.region || me.region === 1" class="muted">这个人第一次出现、或再次上线时，会发一条提醒。</p>
    <p v-if="me.remote_attack && (!me.region || me.region === 1)" class="lock-row">
      <label v-if="me.high_tier" class="switch">
        <input type="checkbox" :checked="autoLock" @change="saveAutoLock" />
        自动锁敌
      </label>
      <button type="button" class="ghost" @click="advanced = !advanced">{{ advanced ? "收起" : "高级配置" }}</button>
      <span v-if="me.high_tier" class="muted">{{ autoLock ? "已打开。订阅的人在城里就会排队攻打。" : "已关闭。" }}同一个人一直在城里，不会重复排。</span>
    </p>
    <div v-if="me.remote_attack && advanced && (!me.region || me.region === 1)" class="advanced">
      <form class="lock-row" @submit.prevent="saveLockCards().catch((e) => showErr(e.message))">
        <label>1小时内最多恢复卡<input v-model="lockCards" class="mins" inputmode="numeric" required /></label>
        <button type="submit">保存</button>
        <span class="muted">{{ lockNote }}</span>
      </form>
      <p class="muted">只限制自动锁敌。1 小时内最多开这么多张，用满就跳过这一单。</p>
      <form class="lock-row retreat-row" @submit.prevent="saveRetreat().catch((e) => showErr(e.message))">
        <span class="switch">打完后退</span>
        <label class="choice"><input type="radio" value="off" v-model="retreatMode" />不后退</label>
        <label class="choice"><input type="radio" value="hops" v-model="retreatMode" />后退几座城</label>
        <label class="choice"><input type="radio" value="city" v-model="retreatMode" />退到指定城市</label>
        <label v-if="retreatMode === 'hops'">座数<input v-model="retreatHops" class="mins" inputmode="numeric" required /></label>
        <label v-if="retreatMode !== 'off'">{{ retreatMode === 'hops' ? '朝向' : '退到' }}
          <select v-model="retreatCity" :required="retreatMode === 'city'">
            <option v-if="retreatMode === 'city'" value="0" disabled>选择城市</option>
            <option v-if="retreatMode === 'hops' && !cities.some((c) => c.name === '马奇诺')" value="0">马奇诺</option>
            <option v-for="c in cities" :key="'r' + c.id" :value="String(c.id)">{{ cityLabel(c) }}</option>
          </select>
        </label>
        <label class="choice"><input type="checkbox" v-model="retreatFail" />没打成也后退</label>
        <button type="submit">保存</button>
        <span class="muted">{{ retreatNote }}</span>
      </form>
      <p class="muted">只对自动锁敌。打完按上面的走法退。已在首都时不退。两种走法只能选一种。</p>
    </div>
    <p v-if="lockHint" class="muted">{{ lockHint }}</p>
    <p v-if="!items.length" class="muted">还没有订阅。</p>
    <div v-else class="subs">
      <details v-for="c in citySubs" :key="c.city_id" class="sub" :open="isSubOpen(c.city_id)" @toggle="onSubToggle(c.city_id, $event)">
        <summary>
          <span class="sub-name">{{ cityText(c) }}</span>
          <span v-if="c.present" class="on">在城里</span>
          <span class="muted">{{ c.people.length }} 人</span>
        </summary>
        <div v-for="it in c.people" :key="it.uid" class="sub-city">
          <span class="sub-name">{{ it.name || it.uid }}</span>
          <span v-if="it.name" class="muted">{{ it.uid }}</span>
          <span class="sub-status" :class="it.present ? 'on' : 'off'">{{ statusOf(it) }}<template v-if="it.present && it.page != null"> · 第{{ it.page }}页</template></span>
          <span class="sub-time muted">{{ whenOf(it) }}</span>
          <span class="sub-actions">
            <button v-if="me.high_tier && it.present" type="button" class="ghost" title="给这个人排一条自动索敌" :disabled="locking === lockKey(it)" @click="lockOne(it).catch((e) => showErr(e.message, 'watch'))">索敌</button>
            <span v-if="me.high_tier" class="skip-switch">
              <span class="switch">跳过</span>
              <el-switch
                class="daily-switch"
                size="large"
                inline-prompt
                active-text="开"
                inactive-text="关"
                :model-value="!!it.skip"
                :loading="skipSwitching === lockKey(it)"
                @change="saveSkip(it, $event)"
              />
            </span>
            <button type="button" class="ghost" @click="removeSub(it)">取消</button>
          </span>
        </div>
      </details>
    </div>
  </section>
</template>
