<script setup>
import { computed, ref, watch } from "vue";
import { ElSwitch } from "element-plus";
import "element-plus/es/components/switch/style/css";
import FoldPart from "../components/FoldPart.vue";

const dailyAt = defineModel("dailyAt", { type: String, required: true });
const guildLevel = defineModel("guildLevel", { type: String, required: true });
const pveStages = defineModel("pveStages", { type: String, required: true });
const modoCards = defineModel("modoCards", { type: String, required: true });
const modoAt = defineModel("modoAt", { type: String, required: true });
const guildAccept = defineModel("guildAccept", { type: Array, required: true });

const props = defineProps({
  dailyQq: { type: String, default: "" },
  campaignTasks: { type: Array, required: true },
  progressTasks: { type: Array, required: true },
  dailyJobs: { type: Array, required: true },
  guildBoard: { type: Object, default: null },
  guildCatalog: { type: Array, default: () => [] },
  guildAcceptNote: { type: String, default: "" },
  saveGuildAccept: { type: Function, required: true },
  dailyAtNote: { type: String, default: "" },
  modoAtNote: { type: String, default: "" },
  dailyNote: { type: String, default: "" },
  dailySwitching: { type: String, default: "" },
  err: { type: String, default: "" },
  errAt: { type: String, default: "" },
  proc: { type: Object, default: null },
  runDaily: { type: Function, required: true },
  cancelDaily: { type: Function, required: true },
  saveDailyAt: { type: Function, required: true },
  saveModoAt: { type: Function, required: true },
  saveDailySwitch: { type: Function, required: true },
  addModo: { type: Function, required: true },
  showErr: { type: Function, required: true },
  showCamp: { type: Boolean, default: false },
  campTask: { type: Object, default: null },
  campJob: { type: Object, default: null },
  thew: { default: null },
  score: { default: null },
  guildLevelNote: { type: String, default: "" },
  saveGuildLevel: { type: Function, required: true },
  runGuildCamp: { type: Function, required: true },
  runCampClaim: { type: Function, required: true },
  rewardJob: { type: Object, default: null },
  printJob: { type: Object, default: null },
});

function liveText(n) {
  if (n === null || n === undefined || n === "") return "还没读到";
  const num = Number(n);
  if (!Number.isFinite(num)) return "还没读到";
  return Math.trunc(num).toLocaleString("zh-CN");
}

const guildClaimable = computed(() =>
  (props.guildBoard?.tasks || []).filter((it) => it.state === "可领奖").length);

const guildTask = ref("");

watch(() => props.guildCatalog, (list) => {
  const names = (list || []).map((it) => it.name);
  if (!names.length) {
    guildTask.value = "";
    return;
  }
  if (!names.includes(guildTask.value)) guildTask.value = names[0];
}, { immediate: true });

const guildCurrent = computed(() =>
  (props.guildCatalog || []).find((it) => it.name === guildTask.value) || null);

const guildPicked = computed(() =>
  (props.guildCatalog || []).flatMap((task) => {
    const stars = (task.stars || []).filter((star) => guildAccept.value.includes(star.id));
    return stars.length ? [{ name: task.name, stars }] : [];
  }));

function guildOn(id) {
  return guildAccept.value.includes(id);
}

function toggleGuild(id, on) {
  const cur = guildAccept.value;
  if (on) {
    if (!cur.includes(id)) guildAccept.value = cur.concat(id);
    return;
  }
  if (cur.includes(id)) guildAccept.value = cur.filter((x) => x !== id);
}
</script>

<template>
  <section>
    <h2>日常任务</h2>
    <p v-if="dailyQq">攻打 QQ {{ dailyQq }}</p>
    <p v-else class="muted">还没绑定攻打 QQ。按页面上方的步骤点登录并扫码。一个登录账号只绑一个攻打号，这里的每一项都用那个号做。</p>
    <p class="muted">由这个账号的攻打线程执行，不另开连接。正在打的那一单会先打完，然后做这项。后面的攻打单排在它后面。</p>
    <form class="lock-row" @submit.prevent="runDaily('daily', { stages: pveStages }).catch((e) => showErr(e.message))">
      <span class="switch">每日任务</span>
      <button type="submit">跑一轮</button>
    </form>
    <form class="lock-row" @submit.prevent="saveDailyAt().catch((e) => showErr(e.message))">
      <span class="switch">定时执行</span>
      <label>北京时间<input v-model="dailyAt" type="time" class="clock" /></label>
      <button type="submit">保存</button>
      <span class="muted">{{ dailyAtNote }}</span>
    </form>
    <p class="muted">按下面今日进度里打开的项做。开关记在这个登录账号上。今日次数记在这个攻打号上，换一个号单独算。填了时间就每天到点再跑一轮，留空不定时。标着恢复中的项不会执行。</p>
    <details class="campaign-box">
      <summary>征战世界</summary>
      <form class="campaign-line" @submit.prevent="runDaily('pve', { stages: pveStages }).catch((e) => showErr(e.message))">
        <span class="campaign-ops">
          <input v-model="pveStages" aria-label="关卡" placeholder="终点，例如 150" />
          <button type="submit">开始征战</button>
        </span>
      </form>
      <div v-for="it in campaignTasks" :key="it.key" class="campaign-line">
        <span class="switch">{{ it.name }}</span>
        <span class="campaign-ops">
          <el-switch
            class="daily-switch"
            size="large"
            inline-prompt
            active-text="开"
            inactive-text="关"
            :model-value="it.on"
            :loading="dailySwitching === it.key"
            :disabled="it.locked"
            @change="saveDailySwitch(it, $event)"
          />
          <span class="muted">今日 {{ it.done }}/{{ it.max }}</span>
        </span>
      </div>
      <p class="muted">征战和命令行 --pve 同一套。填一个终点，就从当前关打到这一关。还没到就接着打，不重开。已经到了或超过，免费重开一次，再从第 1 关打到终点；打到了还有免费次数，再重开一次，再从第 1 关打。这一轮没打过就停，不再重开。一天最多 2 次。留空只打当前这一关。第三次、第4次排在每日领奖之后，清理背包再排在这两次后面，将领授勋和加强授勋排在清理背包后面；还在往终点打的这一轮先不做。第三次重开之后要从第 1 关打到终点，打完才发第4次；第4次也是重开后再打到终点。只重开没打完不算完成。第4次扣 100 勋章。第三次是付费重征。默认关。</p>
    </details>
    <form class="lock-row" @submit.prevent="addModo().catch((e) => showErr(e.message))">
      <span class="switch">刷摩多军团</span>
      <label class="choice">恢复卡<input v-model="modoCards" class="mins" inputmode="numeric" required /></label>
      <button type="submit">提交</button>
    </form>
    <form class="lock-row" @submit.prevent="saveModoAt().catch((e) => showErr(e.message))">
      <span class="switch">定时刷摩多</span>
      <label>北京时间<input v-model="modoAt" type="time" class="clock" /></label>
      <button type="submit">保存</button>
      <span class="muted">{{ modoAtNote }}</span>
    </form>
    <p class="muted">按攻打号的国家，去离自己最近的一座摩多军团。先走进那座城，召唤支援兵，再打。召唤失败时用功勋补一轮支援兵，再召唤一次；紧接着还失败就停。恢复卡都在这一座用完。0 表示不用卡，行动力不够就停。提交后跳到国战助手，订单和进度都在那里。击退数量按 4 次扫荡算 1 个。要这个号已经挂机保活。填了时间就每天到点按这里的恢复卡数量再刷一轮，刷完再领一次国家宝箱。正在打的那一单会先打完。留空不定时。</p>
    <p v-if="dailyNote" class="muted">{{ dailyNote }}</p>
    <p v-if="err && errAt === 'daily'" class="err">{{ err }}</p>
    <details class="guild-fold">
      <summary>
        公会任务
        <span class="muted">功能尚在完善</span>
        <span v-if="guildCatalog.length" class="muted">接受 {{ guildAccept.length }} 项</span>
        <span v-if="!guildBoard" class="muted">还没读到</span>
        <span v-else class="muted">今日参与 {{ guildBoard.finish }}/{{ guildBoard.cap }} · {{ guildClaimable ? "身上 " + guildClaimable + " 条可以领" : "现在不能领奖" }}</span>
      </summary>
      <FoldPart title="配置">
        <p class="muted">先选任务，再勾这一项要接的星级。星级就是等级，说明写在星级旁边。没改过时勾着现在会接的：4 星和 5 星，不接摧毁基地、战争令牌、探索、消耗勋章、公会捐献。保存后下一轮按这份来。领奖不看这份勾选，整队做完仍会领。</p>
        <p v-if="!guildCatalog.length" class="muted">还没读到任务表。</p>
        <template v-else>
          <label class="guild-task">任务
            <select v-model="guildTask">
              <option v-for="task in guildCatalog" :key="task.name" :value="task.name">{{ task.name }}</option>
            </select>
          </label>
          <div v-if="guildCurrent" class="guild-stars">
            <label v-for="star in guildCurrent.stars" :key="star.id" class="choice">
              <input
                type="checkbox"
                :checked="guildOn(star.id)"
                @change="toggleGuild(star.id, $event.target.checked)"
              />
              {{ star.star }}星
              <span class="muted">{{ star.detail }}</span>
            </label>
          </div>
          <p v-if="guildPicked.length" class="guild-picked">
            <button
              v-for="row in guildPicked"
              :key="row.name"
              type="button"
              class="ghost"
              :class="{ here: row.name === guildTask }"
              @click="guildTask = row.name"
            >{{ row.name }} {{ row.stars.map((s) => s.star).join("、") }}星</button>
          </p>
          <p v-else class="muted">现在一项都不接。</p>
        </template>
        <form class="lock-row" @submit.prevent="saveGuildAccept().catch((e) => showErr(e.message))">
          <button type="submit">保存</button>
          <span v-if="guildAcceptNote" class="muted">{{ guildAcceptNote }}</span>
        </form>
      </FoldPart>
      <p v-if="!guildBoard" class="muted">还没读到公会任务</p>
      <template v-else>
        <p class="muted">今日参与是游戏里的参与次数。参加一次加一，身上这些任务已经算进去了，不再另加。领奖不加次数。活跃任务是另一项，不进这 5 个。可领奖是整队都完成，游戏里按钮是领取。自己做完、队友还没齐是等队友，游戏里是强制完成，这里不强制完成。<span v-if="guildBoard.read_at"> {{ guildBoard.read_at }} 读到的。</span></p>
        <p v-if="!guildBoard.tasks.length" class="muted">身上没有任务。</p>
        <div v-else class="wide">
          <table>
            <thead>
              <tr><th>任务</th><th>星</th><th>状态</th><th>进度</th></tr>
            </thead>
            <tbody>
              <tr v-for="(it, i) in guildBoard.tasks" :key="i">
                <td>
                  <div>{{ it.name }}</div>
                  <div v-if="it.detail" class="muted">{{ it.detail }}</div>
                </td>
                <td>{{ it.star ? it.star + "星" : "—" }}</td>
                <td>{{ it.state }}</td>
                <td>{{ it.progress || "—" }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </template>
    </details>
    <details v-if="showCamp" class="guild-fold">
      <summary>
        公会战役
        <span v-if="campTask" class="muted">今日 {{ campTask.done }}/{{ campTask.max }}</span>
        <span class="muted">体力 {{ liveText(thew) }} · 当前积分 {{ liveText(score) }}</span>
      </summary>
      <div v-if="campTask" class="campaign-line">
        <span class="switch">{{ campTask.name }}</span>
        <span class="campaign-ops">
          <el-switch
            class="daily-switch"
            size="large"
            inline-prompt
            active-text="开"
            inactive-text="关"
            :model-value="campTask.on"
            :loading="dailySwitching === campTask.key"
            :disabled="campTask.locked"
            @change="saveDailySwitch(campTask, $event)"
          />
          <span v-if="campTask.locked" class="muted">功能尚在恢复中...</span>
          <span class="muted">今日 {{ campTask.done }}/{{ campTask.max }}</span>
        </span>
      </div>
      <form class="lock-row" @submit.prevent="saveGuildLevel().catch((e) => showErr(e.message))">
        <span class="switch">攻打等级</span>
        <label>等级<input v-model="guildLevel" class="mins" inputmode="numeric" required /></label>
        <button type="submit">保存</button>
        <button type="button" @click="runGuildCamp().catch((e) => showErr(e.message))">进攻</button>
        <button type="button" @click="runCampClaim('camp_reward').catch((e) => showErr(e.message))">领奖励</button>
        <button type="button" @click="runCampClaim('camp_print').catch((e) => showErr(e.message))">领图纸</button>
      </form>
      <p v-if="guildLevelNote" class="muted">{{ guildLevelNote }}</p>
      <p v-if="campJob">{{ campJob.status }} {{ campJob.detail }}<button v-if="campJob.status === '排队' || campJob.status === '正在做'" type="button" class="ghost" @click="cancelDaily(campJob).catch((e) => showErr(e.message))">关停</button></p>
      <p v-if="rewardJob">战役奖励 {{ rewardJob.status }} {{ rewardJob.detail }}<button v-if="rewardJob.status === '排队' || rewardJob.status === '正在做'" type="button" class="ghost" @click="cancelDaily(rewardJob).catch((e) => showErr(e.message))">关停</button></p>
      <p v-if="printJob">图纸 {{ printJob.status }} {{ printJob.detail }}<button v-if="printJob.status === '排队' || printJob.status === '正在做'" type="button" class="ghost" @click="cancelDaily(printJob).catch((e) => showErr(e.message))">关停</button></p>
      <p>体力 {{ liveText(thew) }} · 当前积分 {{ liveText(score) }}</p>
      <p class="muted">进入这一页会读一次体力和当前积分。只在周五 10:00 到周六 22:00（本机时间）进攻和领奖。点进攻就按体力打这一轮。同一等级一直打，直到体力不够、体力不再下降或被拒绝。领奖励、领图纸单独发，不跟在进攻后面。等级记在这个登录账号上。</p>
    </details>
    <div class="lock-row">
      <h2>最近执行</h2>
      <button type="button" @click="runDaily('guild_claim').catch((e) => showErr(e.message))">一键领取</button>
    </div>
    <p v-if="!dailyJobs.length" class="muted">还没有执行记录。</p>
    <div v-else class="wide">
      <table class="daily-jobs">
        <thead>
          <tr><th>项目</th><th>状态</th><th>说明</th><th>北京时间</th></tr>
        </thead>
        <tbody>
          <tr v-for="it in dailyJobs" :key="it.id">
            <td>{{ it.label }}</td>
            <td>{{ it.status }}<button v-if="it.status === '排队' || it.status === '正在做'" type="button" class="ghost" @click="cancelDaily(it).catch((e) => showErr(e.message))">关停</button></td>
            <td class="reason">{{ it.detail || "—" }}</td>
            <td>{{ it.created_at || "—" }}</td>
          </tr>
        </tbody>
      </table>
    </div>
    <h2>今日进度</h2>
    <p class="muted">点开关就保存。跑一轮时按这里的开和关做。标着恢复中的项先不能开。</p>
    <p v-if="!progressTasks.length" class="muted">还没有任务表。</p>
    <div v-else class="wide">
      <table>
        <thead>
          <tr><th>任务</th><th>开关</th><th>今日</th></tr>
        </thead>
        <tbody>
          <tr v-for="it in progressTasks" :key="it.key">
            <td>
              <div>{{ it.name }}</div>
              <div v-if="it.hint" class="muted">{{ it.hint }}</div>
            </td>
            <td>
              <el-switch
                class="daily-switch"
                size="large"
                inline-prompt
                active-text="开"
                inactive-text="关"
                :model-value="it.on"
                :loading="dailySwitching === it.key"
                :disabled="it.locked"
                @change="saveDailySwitch(it, $event)"
              />
              <span v-if="it.locked" class="muted">功能尚在恢复中...</span>
              <span v-else-if="it.key === '公会任务'" class="muted">功能尚在完善</span>
            </td>
            <td>{{ it.key === "公会任务" && guildBoard ? guildBoard.finish : it.done }}/{{ it.max }}</td>
          </tr>
        </tbody>
      </table>
    </div>
  </section>
</template>
