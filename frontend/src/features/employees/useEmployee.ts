/** One employee's profile, shaped by the caller's role (FR-EMP-06, `GET /employees/{id}`). */
import { useQuery } from '@tanstack/vue-query'
import { computed, type Ref } from 'vue'

import { api, unwrap, type Schemas } from '@/api/client'

export type EmployeeView =
  | Schemas['EmployeeHRView']
  | Schemas['EmployeeSelfView']
  | Schemas['EmployeeProfileView']
  | Schemas['EmployeeDirectoryView']

export function useEmployee(id: Ref<string>) {
  return useQuery({
    queryKey: computed(() => ['employees', 'profile', id.value]),
    queryFn: async (): Promise<EmployeeView> =>
      unwrap(
        await api.GET('/employees/{employee_id}', {
          params: { path: { employee_id: id.value } },
        }),
      ),
  })
}

/**
 * The manager's name, from their directory entry (any role may read it). A manager
 * the caller cannot see (an Employee looking at an exited manager) has no name.
 */
export function useManagerName(managerId: Ref<string | null | undefined>) {
  return useQuery({
    queryKey: computed(() => ['employees', 'profile', managerId.value]),
    enabled: computed(() => Boolean(managerId.value)),
    queryFn: async (): Promise<EmployeeView> =>
      unwrap(
        await api.GET('/employees/{employee_id}', {
          params: { path: { employee_id: managerId.value ?? '' } },
        }),
      ),
    select: (manager) => [manager.first_name, manager.last_name].filter(Boolean).join(' '),
  })
}
