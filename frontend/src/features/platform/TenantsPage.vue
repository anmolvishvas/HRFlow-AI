<script setup lang="ts">
/**
 * Tenants (FR-AUTH-11, DESIGN §3.2 T1 list): metadata only, no tenant employee
 * data (PRD §4). A Super Admin creates, suspends and reactivates tenants here.
 */
import { computed, ref } from 'vue'

import { ApiError } from '@/api/client'
import FormAlert from '@/components/patterns/FormAlert.vue'
import PageHeader from '@/components/patterns/PageHeader.vue'
import HfBadge from '@/components/ui/HfBadge.vue'
import HfButton from '@/components/ui/HfButton.vue'
import { formatDate } from '@/lib/format'
import { toneForStatus } from '@/lib/statusTone'

import CreateTenantDialog from './CreateTenantDialog.vue'
import TenantStatusDialog from './TenantStatusDialog.vue'
import { TENANTS_PAGE_SIZE, useTenants, type Tenant } from './useTenants'

const page = ref(1)
const { data, error, isError, isFetching, isPending, refetch } = useTenants(page)

const total = computed(() => data.value?.total ?? 0)
const first = computed(() => (page.value - 1) * TENANTS_PAGE_SIZE + 1)
const last = computed(() => first.value + (data.value?.items.length ?? 0) - 1)
const requestId = computed(() => (error.value instanceof ApiError ? error.value.requestId : null))

const creating = ref(false)
const changing = ref(false)
const selected = ref<Tenant | null>(null)
/** Confirms the user's own last action (DESIGN §5.10). */
const notice = ref<string | null>(null)

function openCreate(): void {
  notice.value = null
  creating.value = true
}

function openStatusChange(tenant: Tenant): void {
  notice.value = null
  selected.value = tenant
  changing.value = true
}

function onCreated(tenant: Tenant, adminEmail: string): void {
  page.value = 1
  notice.value = `${tenant.name} was created. An invite was sent to ${adminEmail}.`
}

function onChanged(tenant: Tenant): void {
  notice.value =
    tenant.status === 'suspended'
      ? `${tenant.name} was suspended. Its users were signed out.`
      : `${tenant.name} was reactivated.`
}

const STATUS_LABELS: Record<string, string> = { active: 'Active', suspended: 'Suspended' }

/** The API sends timestamps; the platform has no time zone of its own, so dates are UTC. */
function createdOn(timestamp: string): string {
  return formatDate(timestamp.slice(0, 10))
}
</script>

<template>
  <PageHeader title="Tenants" subtitle="Organisations on this installation, newest first.">
    <template #actions>
      <HfButton variant="primary" @click="openCreate">Create tenant</HfButton>
    </template>
  </PageHeader>
  <FormAlert v-if="notice" :key="notice" tone="success" class="mb-4">{{ notice }}</FormAlert>
  <CreateTenantDialog v-model:open="creating" @created="onCreated" />
  <TenantStatusDialog v-model:open="changing" :tenant="selected" @changed="onChanged" />

  <template v-if="isError && !data">
    <FormAlert :request-id="requestId">Couldn't load tenants.</FormAlert>
    <HfButton class="mt-4" @click="refetch()">Retry</HfButton>
  </template>

  <section
    v-else
    class="overflow-hidden rounded-lg border border-default bg-surface"
    aria-label="Tenants"
    :aria-busy="isFetching"
  >
    <p v-if="isPending" role="status" class="sr-only">Loading tenants…</p>
    <div v-if="data && data.items.length === 0 && page === 1" class="px-6 py-12 text-center">
      <h2 class="text-title text-primary">No tenants yet</h2>
      <p class="mt-1 text-body text-secondary">Organisations you create appear here.</p>
      <HfButton class="mt-4" variant="primary" @click="openCreate">Create tenant</HfButton>
    </div>
    <table v-else class="w-full text-left">
      <thead class="bg-subtle text-label text-secondary">
        <tr>
          <th scope="col" class="px-4 py-3">Name</th>
          <th scope="col" class="px-4 py-3">Slug</th>
          <th scope="col" class="px-4 py-3">Status</th>
          <th scope="col" class="px-4 py-3 text-right">Active users</th>
          <th scope="col" class="px-4 py-3 text-right">Invited</th>
          <th scope="col" class="px-4 py-3">Created</th>
          <th scope="col" class="px-4 py-3 text-right"><span class="sr-only">Actions</span></th>
        </tr>
      </thead>
      <tbody class="text-body text-primary">
        <template v-if="isPending">
          <tr v-for="row in 3" :key="row" class="h-12 border-b border-default">
            <td v-for="cell in 7" :key="cell" class="px-4">
              <span class="block h-4 rounded-sm bg-subtle" />
            </td>
          </tr>
        </template>
        <tr
          v-for="tenant in data?.items ?? []"
          v-else
          :key="tenant.id"
          class="h-12 border-b border-default last:border-b-0"
        >
          <td class="px-4 text-body-strong">{{ tenant.name }}</td>
          <td class="px-4 font-mono text-mono text-secondary">{{ tenant.slug }}</td>
          <td class="px-4">
            <HfBadge :tone="toneForStatus(tenant.status)">
              {{ STATUS_LABELS[tenant.status] ?? tenant.status }}
            </HfBadge>
          </td>
          <td class="px-4 text-right tabular-nums">{{ tenant.active_users }}</td>
          <td class="px-4 text-right tabular-nums">{{ tenant.invited_users }}</td>
          <td class="px-4">{{ createdOn(tenant.created_at) }}</td>
          <td class="px-4 text-right">
            <HfButton
              size="compact"
              :aria-label="`${tenant.status === 'active' ? 'Suspend' : 'Reactivate'} ${tenant.name}`"
              @click="openStatusChange(tenant)"
            >
              {{ tenant.status === 'active' ? 'Suspend' : 'Reactivate' }}
            </HfButton>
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
        <template v-else>No tenants on this page</template>
      </p>
      <div class="flex gap-2">
        <HfButton size="compact" :disabled="page === 1" @click="page -= 1">Previous</HfButton>
        <HfButton size="compact" :disabled="page * TENANTS_PAGE_SIZE >= total" @click="page += 1">
          Next
        </HfButton>
      </div>
    </footer>
  </section>
</template>
