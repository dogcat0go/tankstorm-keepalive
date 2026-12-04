<script setup>
import { computed } from "vue";

const props = defineProps({
  detail: { type: String, default: "" },
});

const parts = computed(() => {
  const raw = String(props.detail || "");
  const mark = "\n收益\n";
  const at = raw.indexOf(mark);
  if (at < 0) return { head: raw, gain: "" };
  return { head: raw.slice(0, at), gain: raw.slice(at + mark.length) };
});
</script>

<template>
  <span>{{ parts.head || "—" }}</span>
  <details v-if="parts.gain" class="gain-fold">
    <summary>收益</summary>
    <div>{{ parts.gain }}</div>
  </details>
</template>
