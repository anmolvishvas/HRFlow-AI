<script setup lang="ts">
/**
 * Button (DESIGN §5.1). Variants: primary, secondary, ai (only to invoke AI,
 * never to approve or commit), danger, ghost. Sizes: default 40 px, compact 32 px.
 */
import { computed } from 'vue'

type Variant = 'primary' | 'secondary' | 'ai' | 'danger' | 'ghost'
type Size = 'default' | 'compact'

const props = withDefaults(
  defineProps<{
    variant?: Variant
    size?: Size
    type?: 'button' | 'submit' | 'reset'
    loading?: boolean
    disabled?: boolean
  }>(),
  { variant: 'secondary', size: 'default', type: 'button', loading: false, disabled: false },
)

const VARIANT_CLASSES: Record<Variant, string> = {
  primary: 'bg-brand text-on-brand hover:bg-brand-hover',
  secondary: 'bg-surface text-primary border border-strong hover:bg-subtle',
  ai: 'bg-ai text-on-brand hover:bg-ai-hover',
  danger: 'bg-danger text-on-brand hover:bg-danger-hover',
  ghost: 'bg-transparent text-brand hover:bg-subtle',
}

const SIZE_CLASSES: Record<Size, string> = {
  default: 'h-10 px-4',
  compact: 'h-8 px-3',
}

const isInactive = computed(() => props.disabled || props.loading)

const classes = computed(() => [
  'inline-flex items-center justify-center gap-2 rounded-md text-body font-medium transition-colors',
  SIZE_CLASSES[props.size],
  isInactive.value
    ? 'cursor-not-allowed bg-subtle text-disabled border border-transparent'
    : VARIANT_CLASSES[props.variant],
])
</script>

<template>
  <button :type="type" :class="classes" :disabled="isInactive" :aria-busy="loading || undefined">
    <span
      v-if="loading"
      class="size-4 animate-spin rounded-full border-2 border-current border-t-transparent"
      aria-hidden="true"
    />
    <slot />
  </button>
</template>
