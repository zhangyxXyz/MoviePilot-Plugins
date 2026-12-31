<script setup>
import PolicyRules from './PolicyRules.vue'

defineProps({
  short: { type: String, default: '' },
  full: { type: [String, Array], default: '' },
})
</script>

<template>
  <VMenu v-if="Array.isArray(full)" location="top" open-on-hover open-on-click :close-on-content-click="false"
         :open-delay="180" :close-delay="160" :offset="8" width="480" max-width="calc(100vw - 32px)">
    <template #activator="{ props }">
      <button v-bind="props" type="button" class="policy-text__trigger">{{ short }}</button>
    </template>
    <VSheet class="policy-text__panel" rounded="lg" border elevation="6">
      <PolicyRules :sections="full" />
    </VSheet>
  </VMenu>
  <span v-else class="policy-text">
    <VTooltip :text="full" location="top" max-width="520">
      <template #activator="{ props }">
        <span v-bind="props" class="policy-text__short" tabindex="0">{{ short }}</span>
      </template>
    </VTooltip>
    <span class="policy-text__full">{{ full }}</span>
  </span>
</template>

<style scoped>
.policy-text { overflow-wrap: anywhere; }
.policy-text__trigger {
  color: inherit;
  font: inherit;
  text-align: inherit;
  text-decoration: underline dotted;
  text-underline-offset: .22em;
  text-decoration-color: rgba(var(--v-theme-on-surface), .42);
  cursor: pointer;
}
.policy-text__trigger:is(:hover, :focus-visible, [aria-expanded="true"]) { color: rgb(var(--v-theme-primary)); }
.policy-text__panel {
  padding: 14px 18px;
  overflow-y: auto;
  overscroll-behavior: contain;
  max-block-size: min(78dvh, 42rem);
}
.policy-text__short { cursor: help; }
.policy-text__full { display: none; }
@media (max-width: 699px) {
  .policy-text__short { display: none; }
  .policy-text__full { display: inline; }
}
</style>
