/** Reads the backend liveness and readiness endpoints (API §13) for the foundation status card. */
import { ref, type Ref } from 'vue'

import { apiGet } from '@/api/client'

export type CheckState = 'checking' | 'ok' | 'unavailable'

export function useApiHealth(): {
  live: Ref<CheckState>
  ready: Ref<CheckState>
  refresh: () => Promise<void>
} {
  const live = ref<CheckState>('checking')
  const ready = ref<CheckState>('checking')

  async function check(path: string, target: Ref<CheckState>): Promise<void> {
    target.value = 'checking'
    try {
      await apiGet<{ status: string }>(path)
      target.value = 'ok'
    } catch {
      target.value = 'unavailable'
    }
  }

  async function refresh(): Promise<void> {
    await Promise.all([check('/health/live', live), check('/health/ready', ready)])
  }

  return { live, ready, refresh }
}
