<script setup lang="ts">
/**
 * Foundation home page. No HR features exist yet (see STATUS.md); this page only
 * shows real connectivity to the API, so the stack can be verified end to end.
 */
import { onMounted } from 'vue'

import HfBadge from '@/components/ui/HfBadge.vue'
import HfButton from '@/components/ui/HfButton.vue'
import PageHeader from '@/components/patterns/PageHeader.vue'
import { useApiHealth, type CheckState } from '@/composables/useApiHealth'
import type { Tone } from '@/lib/statusTone'

const { live, ready, refresh } = useApiHealth()

const LABELS: Record<CheckState, { text: string; tone: Tone }> = {
  checking: { text: 'Checking', tone: 'neutral' },
  ok: { text: 'Ready', tone: 'success' },
  unavailable: { text: 'Unavailable', tone: 'danger' },
}

onMounted(() => void refresh())
</script>

<template>
  <PageHeader
    title="HRFlow AI"
    subtitle="Foundation build. HR features are not implemented yet; see STATUS.md."
  >
    <template #actions>
      <HfButton @click="refresh">Check again</HfButton>
    </template>
  </PageHeader>

  <section class="max-w-xl rounded-lg border border-default bg-surface p-4" aria-labelledby="sys">
    <h2 id="sys" class="text-title text-primary">System status</h2>
    <ul class="mt-3 space-y-3">
      <li class="flex items-center justify-between rounded-md bg-subtle px-3 py-2">
        <span class="text-body text-primary">API</span>
        <HfBadge :tone="LABELS[live].tone">{{ LABELS[live].text }}</HfBadge>
      </li>
      <li class="flex items-center justify-between rounded-md bg-subtle px-3 py-2">
        <span class="text-body text-primary">Database and Redis</span>
        <HfBadge :tone="LABELS[ready].tone">{{ LABELS[ready].text }}</HfBadge>
      </li>
    </ul>
  </section>
</template>
