/** Tenant queries and actions (FR-AUTH-11, `/platform/tenants`), newest first. */
import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'
import { computed, type Ref } from 'vue'

import { api, unwrap, type Schemas } from '@/api/client'

export const TENANTS_PAGE_SIZE = 25
const TENANTS_KEY = ['platform', 'tenants'] as const

export type Tenant = Schemas['TenantSummary']

export function useTenants(page: Ref<number>) {
  return useQuery({
    queryKey: computed(() => [...TENANTS_KEY, page.value]),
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

/** Creates the tenant and emails the first Org Admin an invite (API-18). */
export function useCreateTenant() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (body: Schemas['CreateTenantRequest']) =>
      unwrap(await api.POST('/platform/tenants', { body })),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: TENANTS_KEY }),
  })
}

/** Suspends (ending the tenant's sessions at once) or reactivates a tenant. */
export function useSetTenantStatus() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async ({ id, status }: { id: string; status: Tenant['status'] }) =>
      unwrap(
        await api.PATCH('/platform/tenants/{tenant_id}', {
          params: { path: { tenant_id: id } },
          body: { status },
        }),
      ),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: TENANTS_KEY }),
  })
}
