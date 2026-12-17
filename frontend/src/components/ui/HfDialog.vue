<script setup lang="ts">
/**
 * Modal (DESIGN §5.11) on Reka UI: focus trapped, Esc closes, title in `heading`,
 * actions right-aligned in the footer with the primary rightmost.
 */
import {
  DialogContent,
  DialogDescription,
  DialogOverlay,
  DialogPortal,
  DialogRoot,
  DialogTitle,
} from 'reka-ui'

defineProps<{ title: string; description?: string }>()
const open = defineModel<boolean>('open', { required: true })
</script>

<template>
  <DialogRoot v-model:open="open">
    <DialogPortal>
      <DialogOverlay class="fixed inset-0 bg-overlay" />
      <DialogContent
        class="fixed top-1/2 left-1/2 w-[calc(100%-2rem)] max-w-[560px] -translate-x-1/2 -translate-y-1/2 rounded-lg bg-surface p-6 shadow-overlay"
      >
        <DialogTitle class="text-heading text-primary">{{ title }}</DialogTitle>
        <DialogDescription v-if="description" class="mt-2 text-body text-secondary">
          {{ description }}
        </DialogDescription>
        <div class="mt-4">
          <slot />
        </div>
        <div v-if="$slots.footer" class="mt-6 flex justify-end gap-2">
          <slot name="footer" />
        </div>
      </DialogContent>
    </DialogPortal>
  </DialogRoot>
</template>
