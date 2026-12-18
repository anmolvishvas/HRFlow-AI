/**
 * "Reveal (logged)" (DESIGN §8.2, API-26): fetches one Restricted value on request
 * and keeps it only in component state, never in the query cache, for 60 seconds.
 */
import { onBeforeUnmount, ref } from 'vue'

import { api, ApiError, unwrap, type Schemas } from '@/api/client'

export const REVEAL_SECONDS = 60

type Field = Schemas['SensitiveField']
type Value = Schemas['RevealedValue']['value']

export interface Revealed {
  text: string
  /** When it was revealed, "09:14" (DESIGN §2.4: 24-hour). */
  at: string
}

function asText(value: Value): string {
  if (typeof value === 'string') return value
  return `${value.name} (${value.relation}), ${value.phone}`
}

const timeFormat = new Intl.DateTimeFormat('en-GB', { hour: '2-digit', minute: '2-digit' })

function failureMessage(error: unknown): string {
  if (error instanceof ApiError && error.status === 429) {
    return 'Too many reveals. Try again later.'
  }
  if (error instanceof ApiError && error.status === 404) {
    return 'No value is recorded.'
  }
  const requestId = error instanceof ApiError ? error.requestId : null
  return requestId ? `Couldn't reveal. Request ID: ${requestId}` : "Couldn't reveal."
}

function without<T>(record: Partial<Record<Field, T>>, field: Field): Partial<Record<Field, T>> {
  return Object.fromEntries(Object.entries(record).filter(([key]) => key !== field))
}

export function useReveal(employeeId: () => string) {
  const revealed = ref<Partial<Record<Field, Revealed>>>({})
  const errors = ref<Partial<Record<Field, string>>>({})
  const pending = ref<Field | null>(null)
  const timers = new Map<Field, ReturnType<typeof setTimeout>>()

  function hide(field: Field): void {
    clearTimeout(timers.get(field))
    timers.delete(field)
    revealed.value = without(revealed.value, field)
  }

  /** Every call is audited by the server; mutations are never retried (AGENTS §12.2). */
  async function reveal(field: Field): Promise<void> {
    pending.value = field
    errors.value = without(errors.value, field)
    try {
      const result = unwrap(
        await api.POST('/employees/{employee_id}/sensitive/{field}/reveal', {
          params: { path: { employee_id: employeeId(), field } },
        }),
      )
      revealed.value[field] = { text: asText(result.value), at: timeFormat.format(new Date()) }
      timers.set(
        field,
        setTimeout(() => {
          hide(field)
        }, REVEAL_SECONDS * 1000),
      )
    } catch (error) {
      errors.value[field] = failureMessage(error)
    } finally {
      pending.value = null
    }
  }

  // Leaving the page masks everything again (DESIGN §8.2).
  onBeforeUnmount(() => {
    for (const field of [...timers.keys()]) hide(field)
  })

  return { revealed, errors, pending, reveal, hide }
}
