<script setup>
import { onMounted, onUnmounted, ref, watch } from "vue";

const props = defineProps({
  teamId: { type: Number, default: 0 },
  allowed: { type: Boolean, default: false },
});

const INVITE_MAX = 3;
const view = ref({ max: INVITE_MAX, slots: [] });
const err = ref("");
const busy = ref(0);
let timer = 0;

async function api(path, body) {
  const r = await fetch(path, {
    method: body ? "POST" : "GET",
    credentials: "same-origin",
    headers: body ? { "Content-Type": "application/json" } : {},
    body: body ? JSON.stringify(body) : undefined,
  });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(data.error || "请求失败");
  return data;
}

async function load() {
  if (!props.allowed || !props.teamId) {
    view.value = { max: INVITE_MAX, slots: [] };
    return;
  }
  view.value = await api("/api/admin/desk/qr?team_id=" + props.teamId);
}

async function makeQr(slot) {
  if (!props.allowed || !props.teamId || busy.value) return;
  busy.value = slot;
  err.value = "";
  try {
    view.value = await api("/api/admin/desk/qr", { team_id: props.teamId, slot });
  } catch (e) {
    err.value = e.message;
  } finally {
    busy.value = 0;
  }
}

function qrSrc(slot) {
  if (!slot || !slot.qr) return "";
  return "/api/admin/desk/qr-img?team_id=" + props.teamId
    + "&slot=" + slot.slot + "&t=" + encodeURIComponent(slot.qr_at || "");
}

watch(() => [props.teamId, props.allowed], () => {
  load().catch((e) => { err.value = e.message; });
});

onMounted(() => {
  load().catch((e) => { err.value = e.message; });
  timer = setInterval(() => { load().catch(() => {}); }, 1000);
});
onUnmounted(() => {
  clearInterval(timer);
});
</script>

<template>
  <section v-if="teamId" class="desk-qr" aria-label="扫码邀请">
    <h3>扫码邀请</h3>
    <p v-if="!allowed" class="muted">扫码邀请需要高级pro。</p>
    <template v-else>
      <p class="muted">最多邀请 {{ view.max || INVITE_MAX }} 个账号。请对方用自己的手机 QQ 扫屏幕上的码，不要把图存进相册再扫。扫上后这个 QQ 会登录并加入当前编队。扫到指挥者正在用的攻打 QQ 时不会入队，指挥者不会被踢下线。编队任务结束后，只让这些扫码进来的号退出游戏登录；这个 QQ 若还被别的网站账号共用，共用的游戏连接不会被强关。</p>
      <p v-if="err" class="err">{{ err }}</p>
      <div class="desk-qr-slots">
        <div v-for="slot in view.slots" :key="slot.slot" class="desk-qr-slot">
          <p>名额 {{ slot.slot }} · {{ slot.text }}</p>
          <p v-if="slot.note && slot.state !== 'in'" class="err">{{ slot.note }}</p>
          <img v-if="slot.state !== 'in' && qrSrc(slot)" class="qr" :src="qrSrc(slot)" alt="扫码邀请登录二维码" />
          <button
            v-if="slot.state !== 'in'"
            type="button"
            :disabled="busy === slot.slot"
            @click="makeQr(slot.slot)">
            {{ slot.qr ? "重新出码" : "出码" }}
          </button>
        </div>
      </div>
    </template>
  </section>
</template>
