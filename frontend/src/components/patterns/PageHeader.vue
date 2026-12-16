<script setup lang="ts">
/** Page header (DESIGN §3.1): one display title per page, optional subtitle, actions on the right. */
defineProps<{ title: string; subtitle?: string }>()
</script>

<template>
  <header class="mb-6 flex items-start justify-between gap-4">
    <div>
      <h1 class="text-display text-primary">{{ title }}</h1>
      <p v-if="subtitle" class="mt-1 text-body text-secondary">{{ subtitle }}</p>
    </div>
    <div v-if="$slots.actions" class="flex items-center gap-2">
      <slot name="actions" />
    </div>
  </header>
</template>
