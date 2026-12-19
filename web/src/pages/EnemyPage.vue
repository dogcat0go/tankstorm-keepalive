<script setup>
import { ref } from "vue";

const cityId = defineModel("cityId", { type: String, required: true });
const uid = defineModel("uid", { type: String, required: true });

const props = defineProps({
  cities: { type: Array, required: true },
  cityLabel: { type: Function, required: true },
  findPage: { type: Function, required: true },
  err: { type: String, default: "" },
  errAt: { type: String, default: "" },
  showErr: { type: Function, required: true },
});

const result = ref(null);

async function submit() {
  result.value = await props.findPage();
}

function line() {
  const row = result.value;
  if (!row) return "";
  const who = row.name ? `${row.name}（${row.uid}）` : row.uid;
  const where = row.city_name ? `${row.city_name} ` : "";
  if (!row.found) return `${who} 不在${where}的扫描结果里`;
  if (row.page == null) return `${who} 在${where}的扫描里，还没有页码`;
  const when = row.seen_at ? `，扫描时间 ${row.seen_at}` : "";
  return `${who} 在${where}第 ${row.page} 页${when}`;
}
</script>

<template>
  <section>
    <h2>查敌人页码</h2>
    <p class="muted">1 区。按这座城最近一次扫描。页码和监控敌人一样，扫描从 0 起，这里显示加 1。</p>
    <p v-if="err && errAt === 'epage'" class="err">{{ err }}</p>
    <form @submit.prevent="submit().catch((e) => showErr(e.message, 'epage'))">
      <label>城市
        <select v-model="cityId" required>
          <option value="" disabled>选择城市</option>
          <option v-for="c in cities" :key="c.id" :value="String(c.id)">{{ cityLabel(c) }}</option>
        </select>
      </label>
      <label>用户 UID<input v-model="uid" inputmode="numeric" required /></label>
      <button type="submit">查询</button>
    </form>
    <p v-if="result">{{ line() }}</p>
  </section>
</template>
