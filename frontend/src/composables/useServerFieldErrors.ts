/**
 * Server field errors (DESIGN §6.3) kept apart from the client checks, so they stay
 * until the user changes that field. Otherwise the check on blur would clear them
 * as soon as focus moves to the error summary.
 */
import { ref, watch, type Ref } from 'vue'

export function useServerFieldErrors(values: Record<string, unknown>): {
  errors: Ref<Record<string, string>>
  set: (errors: Record<string, string>) => void
  clear: () => void
} {
  const errors = ref<Record<string, string>>({})
  watch(
    () => ({ ...values }),
    (current, previous) => {
      errors.value = Object.fromEntries(
        Object.entries(errors.value).filter(([field]) => current[field] === previous[field]),
      )
    },
  )
  return {
    errors,
    set: (next) => {
      errors.value = { ...next }
    },
    clear: () => {
      errors.value = {}
    },
  }
}
