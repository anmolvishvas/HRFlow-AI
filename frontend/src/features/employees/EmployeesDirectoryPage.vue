<script setup lang="ts">
/**
 * Employees directory (FR-EMP-08, DESIGN §3.2 T1 list, §13): directory fields only,
 * searchable and filtered on the server, 25 to a page, sorted by name.
 */
import { computed, onBeforeUnmount, ref, watch } from 'vue'

import { ApiError } from '@/api/client'
import FormAlert from '@/components/patterns/FormAlert.vue'
import PageHeader from '@/components/patterns/PageHeader.vue'
import HfBadge from '@/components/ui/HfBadge.vue'
import HfButton from '@/components/ui/HfButton.vue'
import HfInput from '@/components/ui/HfInput.vue'
import { usePermission } from '@/composables/usePermission'
import { toneForStatus } from '@/lib/statusTone'

import FilterSelect from './FilterSelect.vue'
import {
  DIRECTORY_PAGE_SIZE,
  NO_FILTERS,
  useDirectory,
  useStructureNames,
  type DirectoryFilters,
  type EmployeeStatus,
  type NamedOption,
} from './useDirectory'

const SEARCH_DELAY_MS = 300

const STATUS_LABELS: Record<EmployeeStatus, string> = {
  onboarding: 'Onboarding',
  active: 'Active',
  notice: 'On notice',
  exited: 'Exited',
}

const { can } = usePermission()
// API-25: only these roles see onboarding and exited employees.
const statuses = computed<EmployeeStatus[]>(() =>
  can('employees.directory.read_inactive')
    ? ['onboarding', 'active', 'notice', 'exited']
    : ['active', 'notice'],
)
const statusOptions = computed(() =>
  statuses.value.map((value) => ({ value, label: STATUS_LABELS[value] })),
)

const filters = ref<DirectoryFilters>({ ...NO_FILTERS })
const searchText = ref('')
const page = ref(1)

let searchTimer: ReturnType<typeof setTimeout> | undefined
watch(searchText, (text) => {
  clearTimeout(searchTimer)
  searchTimer = setTimeout(() => {
    // The API needs 2 characters; a shorter search is the same as none.
    const search = text.trim().length >= 2 ? text.trim() : ''
    if (search !== filters.value.search) {
      filters.value = { ...filters.value, search }
    }
  }, SEARCH_DELAY_MS)
})
onBeforeUnmount(() => {
  clearTimeout(searchTimer)
})

// A new filter starts again from the first page.
watch(
  filters,
  () => {
    page.value = 1
  },
  { deep: true },
)

const filtered = computed(() =>
  Boolean(
    filters.value.search ||
    filters.value.departmentId ||
    filters.value.locationId ||
    filters.value.status,
  ),
)

function clearFilters(): void {
  clearTimeout(searchTimer)
  searchText.value = ''
  filters.value = { ...NO_FILTERS }
}

const { data, error, isError, isFetching, isPending, refetch } = useDirectory(filters, page)
const { departments, designations, locations } = useStructureNames()

function options(list: NamedOption[] | undefined) {
  return (list ?? []).map(({ id, name }) => ({ value: id, label: name }))
}

function namer(list: NamedOption[] | undefined) {
  const names = new Map((list ?? []).map(({ id, name }) => [id, name]))
  return (id: string) => names.get(id) ?? '—'
}

const departmentName = computed(() => namer(departments.data.value))
const designationName = computed(() => namer(designations.data.value))

const total = computed(() => data.value?.total ?? 0)
const first = computed(() => (page.value - 1) * DIRECTORY_PAGE_SIZE + 1)
const last = computed(() => first.value + (data.value?.items.length ?? 0) - 1)
const requestId = computed(() => (error.value instanceof ApiError ? error.value.requestId : null))

function fullName(employee: { first_name: string; last_name: string | null }): string {
  return [employee.first_name, employee.last_name].filter(Boolean).join(' ')
}
</script>

<template>
  <PageHeader title="Employees" subtitle="People in your organisation, sorted by name." />

  <div class="mb-4 flex flex-wrap items-end gap-3" role="search" aria-label="Filter employees">
    <div class="w-72">
      <HfInput v-model="searchText" label="Search name, code or email" />
    </div>
    <FilterSelect
      v-model="filters.departmentId"
      label="Department"
      all-label="All departments"
      :options="options(departments.data.value)"
    />
    <FilterSelect
      v-model="filters.locationId"
      label="Location"
      all-label="All locations"
      :options="options(locations.data.value)"
    />
    <FilterSelect
      v-model="filters.status"
      label="Status"
      all-label="All statuses"
      :options="statusOptions"
    />
    <HfButton v-if="filtered" variant="ghost" @click="clearFilters"> Clear filters </HfButton>
  </div>

  <template v-if="isError && !data">
    <FormAlert :request-id="requestId">Couldn't load employees.</FormAlert>
    <HfButton class="mt-4" @click="refetch()">Retry</HfButton>
  </template>

  <section
    v-else
    class="overflow-hidden rounded-lg border border-default bg-surface"
    aria-label="Employees"
    :aria-busy="isFetching"
  >
    <p v-if="isPending" role="status" class="sr-only">Loading employees…</p>
    <div v-if="data && total === 0 && filtered" class="px-6 py-12 text-center">
      <h2 class="text-title text-primary">No results match these filters</h2>
      <p class="mt-1 text-body text-secondary">Try a different search or fewer filters.</p>
      <HfButton class="mt-4" @click="clearFilters">Clear filters</HfButton>
    </div>
    <div v-else-if="data && total === 0" class="px-6 py-12 text-center">
      <h2 class="text-title text-primary">No employees yet</h2>
      <p class="mt-1 text-body text-secondary">Employees HR adds appear here.</p>
    </div>
    <table v-else class="w-full text-left">
      <thead class="bg-subtle text-label text-secondary">
        <tr>
          <th scope="col" class="px-4 py-3" aria-sort="ascending">Name</th>
          <th scope="col" class="px-4 py-3">Code</th>
          <th scope="col" class="px-4 py-3">Designation</th>
          <th scope="col" class="px-4 py-3">Department</th>
          <th scope="col" class="px-4 py-3">Manager</th>
          <th scope="col" class="px-4 py-3">Status</th>
        </tr>
      </thead>
      <tbody class="text-body text-primary">
        <template v-if="isPending">
          <tr v-for="row in 3" :key="row" class="h-12 border-b border-default">
            <td v-for="cell in 6" :key="cell" class="px-4">
              <span class="block h-4 rounded-sm bg-subtle" />
            </td>
          </tr>
        </template>
        <tr
          v-for="employee in data?.items ?? []"
          v-else
          :key="employee.id"
          class="h-12 border-b border-default last:border-b-0"
        >
          <td class="px-4 text-body-strong">{{ fullName(employee) }}</td>
          <td class="px-4 font-mono text-mono text-secondary">{{ employee.employee_code }}</td>
          <td class="px-4">{{ designationName(employee.designation_id) }}</td>
          <td class="px-4">{{ departmentName(employee.department_id) }}</td>
          <td class="px-4">{{ employee.manager_name ?? '—' }}</td>
          <td class="px-4">
            <HfBadge :tone="toneForStatus(employee.status)">
              {{ STATUS_LABELS[employee.status] }}
            </HfBadge>
          </td>
        </tr>
      </tbody>
    </table>
    <footer
      v-if="data && total > 0"
      class="flex items-center justify-between border-t border-default px-4 py-3"
    >
      <p class="text-body text-secondary">
        <template v-if="data.items.length > 0">
          Showing {{ first }}–{{ last }} of {{ total }}
        </template>
        <template v-else>No employees on this page</template>
      </p>
      <div class="flex gap-2">
        <HfButton size="compact" :disabled="page === 1" @click="page -= 1">Previous</HfButton>
        <HfButton size="compact" :disabled="page * DIRECTORY_PAGE_SIZE >= total" @click="page += 1">
          Next
        </HfButton>
      </div>
    </footer>
  </section>
</template>
