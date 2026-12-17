/**
 * Server state (ARCHITECTURE §2.2). GETs are retried once; mutations never
 * (AGENTS §12.2). Cached data belongs to one session: it is dropped when the
 * session ends, so the next user never sees the previous user's data.
 */
import { QueryClient } from '@tanstack/vue-query'
import { watch } from 'vue'

import { useSessionStore } from '@/features/auth/session'

export function createAppQueryClient(): QueryClient {
  return new QueryClient({
    defaultOptions: { queries: { retry: 1 }, mutations: { retry: false } },
  })
}

export function installSessionCacheReset(queryClient: QueryClient): void {
  const session = useSessionStore()
  watch(
    () => session.status,
    (status) => {
      if (status === 'signed-out') {
        queryClient.clear()
      }
    },
  )
}
