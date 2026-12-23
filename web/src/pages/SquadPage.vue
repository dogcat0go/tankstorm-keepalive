<script setup>
import SquadPanel from "../components/SquadPanel.vue";

defineProps({
  squad: { type: Object, default: null },
  busy: { type: Boolean, default: false },
  renameSquad: { type: Function, default: null },
  inviteMember: { type: Function, default: null },
  kickMember: { type: Function, default: null },
  setTask: { type: Function, default: null },
  answer: { type: Function, default: null },
  showErr: { type: Function, default: null },
  err: { type: String, default: "" },
  errAt: { type: String, default: "" },
});
</script>

<template>
  <section>
    <h2>国战组队</h2>
    <p v-if="err && errAt === 'squad'" class="err">{{ err }}</p>
    <SquadPanel
      :squad="squad"
      :lead="!!(squad && squad.self)"
      :idle="!squad"
      :busy="busy"
      :rename-squad="renameSquad"
      :invite-member="inviteMember"
      :kick-member="kickMember"
      :set-task="setTask"
      :answer="answer"
      :show-err="showErr"
    />
  </section>
</template>
