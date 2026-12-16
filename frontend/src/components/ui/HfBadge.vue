<script setup lang="ts">
/**
 * Status badge (DESIGN §5.2). Describes state only and is never clickable.
 * The leading dot is mandatory when the badge conveys state, so colour is never the only signal.
 */
import { computed } from 'vue'

import type { Tone } from '@/lib/statusTone'

const props = withDefaults(defineProps<{ tone?: Tone; dot?: boolean }>(), {
  tone: 'neutral',
  dot: true,
})

const TONE_CLASSES: Record<Tone, string> = {
  success: 'bg-success-soft text-success',
  warning: 'bg-warning-soft text-warning',
  danger: 'bg-danger-soft text-danger',
  info: 'bg-brand-soft text-brand',
  ai: 'bg-ai-soft text-ai',
  neutral: 'bg-subtle text-secondary',
}

const classes = computed(() => [
  'inline-flex items-center gap-1.5 rounded-sm px-2 py-1 text-label',
  TONE_CLASSES[props.tone],
])
</script>

<template>
  <span :class="classes" :data-tone="tone">
    <span v-if="dot" class="size-1.5 rounded-full bg-current" aria-hidden="true" />
    <slot />
  </span>
</template>
