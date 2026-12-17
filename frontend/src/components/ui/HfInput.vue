<script setup lang="ts">
/**
 * Text input with its label (DESIGN §6.2, §6.3, §12): the label is always visible,
 * and an error is shown under the field and linked with `aria-describedby`.
 */
import { computed, useId } from 'vue'

const props = withDefaults(
  defineProps<{
    label: string
    type?: 'text' | 'email' | 'password'
    autocomplete?: string
    required?: boolean
    error?: string | null
  }>(),
  { type: 'text', autocomplete: 'off', required: false, error: null },
)

const model = defineModel<string>({ required: true })

const id = useId()
const errorId = `${id}-error`
const invalid = computed(() => Boolean(props.error))
</script>

<template>
  <div class="flex flex-col gap-1">
    <label :for="id" class="text-label text-secondary">{{ label }}</label>
    <input
      :id="id"
      v-model="model"
      :type="type"
      :autocomplete="autocomplete"
      :required="required"
      :aria-required="required || undefined"
      :aria-invalid="invalid || undefined"
      :aria-describedby="invalid ? errorId : undefined"
      :class="[
        'h-10 rounded-sm border bg-surface px-3 text-body text-primary',
        invalid ? 'border-danger' : 'border-input',
      ]"
    />
    <p v-if="invalid" :id="errorId" class="text-caption text-danger">{{ error }}</p>
  </div>
</template>
