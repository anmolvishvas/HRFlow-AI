<script setup lang="ts">
/**
 * Restricted fields on a profile (DESIGN §8.1, §8.2): masked by default, with a lock
 * and "Restricted". The API sends only hints and which fields hold a value, so
 * nothing here can show a full value. Revealing one comes with "Reveal (logged)".
 */
import { Lock } from '@lucide/vue'

import type { Schemas } from '@/api/client'
import { maskedHint } from '@/lib/mask'

import { SENSITIVE_LABELS } from './labels'

const props = defineProps<{ summary: Schemas['EmployeeSensitiveSummary'] }>()

type Field = Schemas['SensitiveField']

const HINTS: Partial<Record<Field, 'pan_hint' | 'uan_hint' | 'esi_hint' | 'bank_account_hint'>> = {
  pan: 'pan_hint',
  uan: 'uan_hint',
  esi_number: 'esi_hint',
  bank_account: 'bank_account_hint',
}

const FIELDS = Object.keys(SENSITIVE_LABELS) as Field[]

/** A recorded value shows its hint when it has one; never the value itself. */
function display(field: Field): string {
  if (!props.summary.recorded.includes(field)) {
    return 'Not recorded'
  }
  const hint = HINTS[field]
  return hint ? maskedHint(props.summary[hint]) : '••••••••'
}
</script>

<template>
  <dl class="divide-y divide-default">
    <div
      v-for="field in FIELDS"
      :key="field"
      class="grid grid-cols-[12rem_1fr] items-center gap-4 bg-sensitive px-4 py-3"
    >
      <dt class="flex items-center gap-1.5 text-label text-secondary">
        <Lock class="size-3" aria-hidden="true" />
        {{ SENSITIVE_LABELS[field] }}
      </dt>
      <dd class="text-body text-primary">
        <span v-if="summary.recorded.includes(field)" class="font-mono tabular-nums select-none">
          {{ display(field) }}
        </span>
        <span v-else class="text-secondary">{{ display(field) }}</span>
        <span v-if="summary.recorded.includes(field)" class="sr-only">(Restricted, masked)</span>
      </dd>
    </div>
  </dl>
</template>
