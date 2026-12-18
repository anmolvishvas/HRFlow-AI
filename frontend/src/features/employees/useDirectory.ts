/**
 * Employee directory queries (FR-EMP-08, `GET /employees`, API-25, API-32), plus the
 * department, designation and location names the table and filters show.
 */
import { keepPreviousData, useQuery } from '@tanstack/vue-query'
import { computed, type Ref } from 'vue'

import { api, unwrap, type Schemas } from '@/api/client'

export const DIRECTORY_PAGE_SIZE = 25
/** The API's largest page: structure lists longer than this show only their first 100. */
const STRUCTURE_PAGE_SIZE = 100

export type DirectoryItem = Schemas['EmployeeDirectoryItem']
export type EmployeeStatus = DirectoryItem['status']

export interface DirectoryFilters {
  /** Trimmed, and empty unless it has 2 or more characters (the API's minimum). */
  search: string
  departmentId: string
  locationId: string
  /** Empty for every status the user may see. */
  status: EmployeeStatus | ''
}

export const NO_FILTERS: DirectoryFilters = {
  search: '',
  departmentId: '',
  locationId: '',
  status: '',
}

export function useDirectory(filters: Ref<DirectoryFilters>, page: Ref<number>) {
  return useQuery({
    queryKey: computed(() => ['employees', 'directory', { ...filters.value }, page.value]),
    queryFn: async () => {
      const { search, departmentId, locationId, status } = filters.value
      return unwrap(
        await api.GET('/employees', {
          params: {
            query: {
              ...(search ? { q: search } : {}),
              ...(departmentId ? { department_id: [departmentId] } : {}),
              ...(locationId ? { location_id: [locationId] } : {}),
              ...(status ? { status: [status] } : {}),
              page: page.value,
              page_size: DIRECTORY_PAGE_SIZE,
            },
          },
        }),
      )
    },
    // Keep the current rows on screen while the next page or filter loads (DESIGN §9.1).
    placeholderData: keepPreviousData,
  })
}

export interface NamedOption {
  id: string
  name: string
}

function byName(options: NamedOption[]): NamedOption[] {
  return [...options].sort((a, b) => a.name.localeCompare(b.name))
}

/** Departments, designations and locations, sorted by name, for labels and filters. */
export function useStructureNames() {
  const query = { page: 1, page_size: STRUCTURE_PAGE_SIZE }
  const departments = useQuery({
    queryKey: ['organisation', 'departments', 'names'],
    queryFn: async () => {
      const page = unwrap(await api.GET('/departments', { params: { query } }))
      return byName(page.items.map(({ id, name }) => ({ id, name })))
    },
  })
  const designations = useQuery({
    queryKey: ['organisation', 'designations', 'names'],
    queryFn: async () => {
      const page = unwrap(await api.GET('/designations', { params: { query } }))
      return byName(page.items.map(({ id, title }) => ({ id, name: title })))
    },
  })
  const locations = useQuery({
    queryKey: ['organisation', 'locations', 'names'],
    queryFn: async () => {
      const page = unwrap(await api.GET('/locations', { params: { query } }))
      return byName(page.items.map(({ id, name }) => ({ id, name })))
    },
  })
  return { departments, designations, locations }
}
