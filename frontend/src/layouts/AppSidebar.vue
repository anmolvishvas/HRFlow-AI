<script setup lang="ts">
/** Grouped, permission-aware sidebar (DESIGN §4.2): 240 px, 36 px items, 20 px icons. */
import { computed } from 'vue'
import { RouterLink, useRouter } from 'vue-router'

import { visibleNavigation } from '@/app/navigation'
import { usePermission } from '@/composables/usePermission'

const router = useRouter()
const { can } = usePermission()
const groups = computed(() => visibleNavigation(router, can))
</script>

<template>
  <aside class="w-60 shrink-0 border-r border-default bg-surface" aria-label="Main navigation">
    <div class="flex h-14 items-center px-4 text-title text-primary">HRFlow AI</div>
    <nav class="flex flex-col gap-4 px-2 pb-4">
      <section
        v-for="group in groups"
        :key="group.heading ?? 'top'"
        :aria-label="group.heading ?? undefined"
      >
        <h2 v-if="group.heading" class="px-3 pb-1 text-label text-secondary">
          {{ group.heading }}
        </h2>
        <ul class="flex flex-col gap-0.5">
          <li v-for="item in group.items" :key="item.route">
            <RouterLink
              :to="{ name: item.route }"
              class="flex h-9 items-center gap-2 rounded-sm px-3 text-body-strong text-secondary hover:bg-subtle"
              exact-active-class="bg-brand-soft text-brand"
            >
              <component :is="item.icon" :size="20" :stroke-width="1.5" aria-hidden="true" />
              {{ item.label }}
            </RouterLink>
          </li>
        </ul>
      </section>
    </nav>
  </aside>
</template>
