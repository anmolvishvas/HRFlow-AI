<script setup lang="ts">
/**
 * Form-level message (DESIGN §6.3, §9.3): an error summary that takes focus when
 * shown, or a success message. Unexpected errors show the request ID for support.
 */
import { onMounted, useTemplateRef } from 'vue'

const props = withDefaults(
  defineProps<{ tone?: 'danger' | 'success'; requestId?: string | null }>(),
  { tone: 'danger', requestId: null },
)

const root = useTemplateRef<HTMLElement>('root')

onMounted(() => {
  root.value?.focus()
})

const TONES = {
  danger: 'bg-danger-soft text-danger',
  success: 'bg-success-soft text-success',
} as const
</script>

<template>
  <div
    ref="root"
    :role="props.tone === 'danger' ? 'alert' : 'status'"
    tabindex="-1"
    :class="['rounded-md px-3 py-2 text-body', TONES[props.tone]]"
  >
    <slot />
    <p v-if="requestId" class="mt-1 font-mono text-caption">Request ID: {{ requestId }}</p>
  </div>
</template>
