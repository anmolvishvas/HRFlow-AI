<script setup lang="ts">
/**
 * One labelled filter in a list toolbar (DESIGN §5.3): a native select whose first
 * option, with an empty value, means "no filter".
 */
import { useId } from 'vue'

defineProps<{
  label: string
  /** The text of the empty option, such as "All departments". */
  allLabel: string
  options: { value: string; label: string }[]
}>()

const model = defineModel<string>({ required: true })
const id = useId()
</script>

<template>
  <div class="flex flex-col gap-1">
    <label :for="id" class="text-label text-secondary">{{ label }}</label>
    <select
      :id="id"
      v-model="model"
      class="h-10 rounded-sm border border-input bg-surface px-3 text-body text-primary"
    >
      <option value="">{{ allLabel }}</option>
      <option v-for="option in options" :key="option.value" :value="option.value">
        {{ option.label }}
      </option>
    </select>
  </div>
</template>
