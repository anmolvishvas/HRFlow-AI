<script setup lang="ts">
/**
 * Text input with its label (DESIGN §6.2, §6.3, §12): the label is always visible;
 * helper text and an error sit under the field, linked with `aria-describedby`.
 */
import { computed, useId } from 'vue'

const props = withDefaults(
  defineProps<{
    label: string
    type?: 'text' | 'email' | 'password'
    autocomplete?: string
    required?: boolean
    hint?: string | null
    error?: string | null
  }>(),
  { type: 'text', autocomplete: 'off', required: false, hint: null, error: null },
)

defineEmits<{ blur: [] }>()

// Undefined reads as empty: VeeValidate types a field's value as possibly undefined.
const model = defineModel<string | undefined>({ required: true })

const id = useId()
const errorId = `${id}-error`
const hintId = `${id}-hint`
const invalid = computed(() => Boolean(props.error))
const describedBy = computed(
  () =>
    [props.hint ? hintId : null, invalid.value ? errorId : null].filter(Boolean).join(' ') ||
    undefined,
)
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
      :aria-describedby="describedBy"
      :class="[
        'h-10 rounded-sm border bg-surface px-3 text-body text-primary',
        invalid ? 'border-danger' : 'border-input',
      ]"
      @blur="$emit('blur')"
    />
    <p v-if="hint" :id="hintId" class="text-caption text-secondary">{{ hint }}</p>
    <p v-if="invalid" :id="errorId" class="text-caption text-danger">{{ error }}</p>
  </div>
</template>
