/** Tenant list query (FR-AUTH-11, `GET /platform/tenants`), newest first. */
import { keepPreviousData, useQuery } from '@tanstack/vue-query'
import { computed, type Ref } from 'vue'

import { api, unwrap } from '@/api/client'

export const TENANTS_PAGE_SIZE = 25

export function useTenants(page: Ref<number>) {
  return useQuery({
    queryKey: computed(() => ['platform', 'tenants', page.value]),
    queryFn: async () =>
      unwrap(
        await api.GET('/platform/tenants', {
          params: { query: { page: page.value, page_size: TENANTS_PAGE_SIZE } },
        }),
      ),
    // Keep the current page on screen while the next one loads (DESIGN §9.1).
    placeholderData: keepPreviousData,
  })
}
