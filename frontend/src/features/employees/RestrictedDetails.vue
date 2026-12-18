<script setup lang="ts">
/**
 * Restricted fields on a profile (DESIGN §8.1, §8.2): masked by default, with a lock
 * and "Restricted". The API sends only hints and which fields hold a value; a
 * full value is fetched only through "Reveal (logged)", which the server audits.
 */
import { Lock } from '@lucide/vue'

import type { Schemas } from '@/api/client'
import HfButton from '@/components/ui/HfButton.vue'
import { usePermission } from '@/composables/usePermission'
import { maskedHint } from '@/lib/mask'

import { SENSITIVE_LABELS } from './labels'
import { useReveal } from './useReveal'

const props = defineProps<{ employeeId: string; summary: Schemas['EmployeeSensitiveSummary'] }>()

// HR for any employee, the employee for their own record (API-26); the server re-checks.
const canReveal = usePermission().can('employees.sensitive.reveal')
const { revealed, errors, pending, reveal, hide } = useReveal(() => props.employeeId)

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
      <dd class="flex flex-wrap items-center justify-between gap-2 text-body text-primary">
        <span v-if="!summary.recorded.includes(field)" class="text-secondary">
          {{ display(field) }}
        </span>
        <span v-else-if="revealed[field]" class="flex flex-col">
          <span class="font-mono tabular-nums">{{ revealed[field].text }}</span>
          <span class="text-caption text-secondary"
            >Revealed {{ revealed[field].at }} · logged</span
          >
        </span>
        <span v-else>
          <span class="font-mono tabular-nums select-none">{{ display(field) }}</span>
          <span class="sr-only">(Restricted, masked)</span>
        </span>
        <template v-if="canReveal && summary.recorded.includes(field)">
          <HfButton
            v-if="revealed[field]"
            size="compact"
            :aria-label="`Hide ${SENSITIVE_LABELS[field]}`"
            @click="hide(field)"
          >
            Hide
          </HfButton>
          <HfButton
            v-else
            size="compact"
            :loading="pending === field"
            :disabled="pending !== null && pending !== field"
            :aria-label="`Reveal ${SENSITIVE_LABELS[field]} (logged)`"
            @click="reveal(field)"
          >
            Reveal (logged)
          </HfButton>
        </template>
        <span v-if="errors[field]" role="alert" class="w-full text-caption text-danger">
          {{ errors[field] }}
        </span>
      </dd>
    </div>
  </dl>
</template>
