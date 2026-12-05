<script setup>
import { computed, ref, watch } from "vue";

const props = defineProps({
  rows: { type: Array, required: true },
  rowKey: { type: Function, required: true },
  resetKey: { type: String, default: "" },
});

const pageSize = 10;
const page = ref(1);
const pageText = ref("1");
const pages = computed(() => Math.max(1, Math.ceil(props.rows.length / pageSize)));
const pageNo = computed(() => Math.min(Math.max(1, page.value), pages.value));
const slice = computed(() => props.rows.slice((pageNo.value - 1) * pageSize, pageNo.value * pageSize));

watch(pageNo, (n) => {
  pageText.value = String(n);
});
watch(() => props.resetKey, () => {
  page.value = 1;
});

function jump() {
  const n = Number(String(pageText.value).trim());
  page.value = Number.isFinite(n) ? Math.trunc(n) : pageNo.value;
  pageText.value = String(pageNo.value);
}
</script>

<template>
  <div class="wide">
    <table class="wg">
      <thead>
        <tr><slot name="head" /></tr>
      </thead>
      <tbody>
        <tr v-for="row in slice" :key="rowKey(row)">
          <slot name="row" :row="row" />
        </tr>
      </tbody>
    </table>
  </div>
  <p v-if="pages > 1" class="pager">
    <button type="button" class="ghost" :disabled="pageNo <= 1" @click="page = pageNo - 1">上一页</button>
    <label>页码<input v-model="pageText" class="mins" inputmode="numeric" @change="jump" /></label>
    / {{ pages }}
    <button type="button" class="ghost" :disabled="pageNo >= pages" @click="page = pageNo + 1">下一页</button>
  </p>
</template>
