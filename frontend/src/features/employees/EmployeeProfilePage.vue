<script setup lang="ts">
/**
 * Employee profile (FR-EMP-06, DESIGN §3.2 T2 detail, §13): the identity card and
 * the fields the caller's view holds. The server shapes the view by role (API-24),
 * so a field missing from the view is never shown, and Restricted fields arrive as
 * hints only (DESIGN §8).
 */
import { computed } from 'vue'
import { RouterLink, useRoute } from 'vue-router'

import { ApiError } from '@/api/client'
import FormAlert from '@/components/patterns/FormAlert.vue'
import PageHeader from '@/components/patterns/PageHeader.vue'
import HfBadge from '@/components/ui/HfBadge.vue'
import HfButton from '@/components/ui/HfButton.vue'
import { formatDate } from '@/lib/format'
import { toneForStatus } from '@/lib/statusTone'

import { EMPLOYMENT_TYPE_LABELS, fullName, STATUS_LABELS } from './labels'
import RestrictedDetails from './RestrictedDetails.vue'
import { useStructureNames } from './useDirectory'
import { useEmployee, useManagerName } from './useEmployee'

const route = useRoute()
const id = computed(() => String(route.params.id))

const { data: employee, error, isError, isPending, refetch } = useEmployee(id)
const { data: managerName } = useManagerName(computed(() => employee.value?.manager_id))
const { departments, designations, locations } = useStructureNames()

function nameIn(list: { id: string; name: string }[] | undefined, itemId: string): string {
  return list?.find((item) => item.id === itemId)?.name ?? '—'
}

const notFound = computed(() => error.value instanceof ApiError && error.value.status === 404)
const requestId = computed(() => (error.value instanceof ApiError ? error.value.requestId : null))

const name = computed(() => (employee.value ? fullName(employee.value) : 'Employee'))
const initials = computed(() =>
  employee.value
    ? [employee.value.first_name, employee.value.last_name ?? '']
        .map((part) => part.charAt(0))
        .join('')
        .toUpperCase()
    : '',
)

/** Job and contact rows; only the fields this view holds. */
const details = computed(() => {
  const e = employee.value
  if (!e) return []
  const rows: [string, string][] = [
    ['Employee code', e.employee_code],
    ['Work email', e.work_email],
    ['Designation', nameIn(designations.data.value, e.designation_id)],
    ['Department', nameIn(departments.data.value, e.department_id)],
    ['Location', nameIn(locations.data.value, e.location_id)],
    ['Manager', e.manager_id ? (managerName.value ?? '—') : '—'],
    ['Employment type', EMPLOYMENT_TYPE_LABELS[e.employment_type]],
  ]
  if (e.view !== 'directory') {
    rows.push(['Phone', e.phone ?? '—'], ['Date of joining', formatDate(e.date_of_joining)])
    if (e.probation_end_date) rows.push(['Probation ends', formatDate(e.probation_end_date)])
    if (e.exit_date) rows.push(['Exit date', formatDate(e.exit_date)])
  }
  if (e.view === 'hr' && e.exit_reason) rows.push(['Exit reason', e.exit_reason])
  return rows
})

/** "Designation · Department · Reports to Manager" (DESIGN §13 identity card). */
const jobLine = computed(() => {
  const e = employee.value
  if (!e) return ''
  return [
    nameIn(designations.data.value, e.designation_id),
    nameIn(departments.data.value, e.department_id),
    managerName.value ? `Reports to ${managerName.value}` : null,
  ]
    .filter(Boolean)
    .join(' · ')
})

const summary = computed(() => {
  const e = employee.value
  return e && (e.view === 'hr' || e.view === 'self') ? e.sensitive : null
})
</script>

<template>
  <template v-if="notFound">
    <PageHeader
      title="Employee not found"
      subtitle="This employee does not exist or you can't see them."
    />
    <RouterLink :to="{ name: 'employees' }" class="text-body-strong text-brand underline">
      Back to employees
    </RouterLink>
  </template>

  <template v-else>
    <PageHeader :title="name">
      <template #breadcrumb>
        <RouterLink :to="{ name: 'employees' }" class="text-brand hover:underline"
          >Employees</RouterLink
        >
        <span aria-hidden="true"> / </span>
        <span aria-current="page">{{ name }}</span>
      </template>
    </PageHeader>

    <template v-if="isError && !employee">
      <FormAlert :request-id="requestId">Couldn't load this employee.</FormAlert>
      <HfButton class="mt-4" @click="refetch()">Retry</HfButton>
    </template>

    <p v-else-if="isPending" role="status" class="text-body text-secondary">Loading employee…</p>

    <div v-else-if="employee" class="flex flex-col gap-6">
      <section
        aria-label="Identity"
        class="flex items-center gap-4 rounded-lg border border-default bg-surface p-6"
      >
        <span
          aria-hidden="true"
          class="flex size-14 items-center justify-center rounded-full bg-brand-soft text-title text-brand"
        >
          {{ initials }}
        </span>
        <div class="flex flex-col gap-2">
          <p class="text-body text-secondary">{{ jobLine }}</p>
          <div class="flex gap-2">
            <HfBadge :tone="toneForStatus(employee.status)">
              {{ STATUS_LABELS[employee.status] }}
            </HfBadge>
            <HfBadge :tone="toneForStatus(employee.employment_type)" :dot="false">
              {{ EMPLOYMENT_TYPE_LABELS[employee.employment_type] }}
            </HfBadge>
          </div>
        </div>
      </section>

      <div class="grid grid-cols-12 gap-4">
        <section
          aria-labelledby="details-heading"
          class="col-span-12 rounded-lg border border-default bg-surface lg:col-span-6"
        >
          <h2
            id="details-heading"
            class="border-b border-default px-4 py-3 text-title text-primary"
          >
            Details
          </h2>
          <dl class="divide-y divide-default">
            <div
              v-for="[label, value] in details"
              :key="label"
              class="grid grid-cols-[12rem_1fr] gap-4 px-4 py-3"
            >
              <dt class="text-label text-secondary">{{ label }}</dt>
              <dd class="text-body text-primary">{{ value }}</dd>
            </div>
          </dl>
        </section>

        <section
          aria-labelledby="restricted-heading"
          class="col-span-12 overflow-hidden rounded-lg border border-default bg-surface lg:col-span-6"
        >
          <h2
            id="restricted-heading"
            class="border-b border-default px-4 py-3 text-title text-primary"
          >
            Restricted
          </h2>
          <RestrictedDetails v-if="summary" :employee-id="id" :summary="summary" />
          <p v-else class="px-4 py-6 text-body text-secondary">
            Personal and statutory details are visible to HR and the employee only.
          </p>
        </section>
      </div>
    </div>
  </template>
</template>
