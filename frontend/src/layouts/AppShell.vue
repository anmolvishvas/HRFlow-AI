<script setup lang="ts">
/**
 * App shell (DESIGN §3.1): sidebar, 56 px top bar, content with 32 px padding.
 * A page whose route needs a permission the user lacks shows the 403 state at the
 * same address (DESIGN §4.2); the server refuses its data either way. Search,
 * notifications and the Copilot button arrive with the parts that build them.
 */
import { RouterView } from 'vue-router'

import { usePermission } from '@/composables/usePermission'
import ForbiddenPage from '@/features/system/ForbiddenPage.vue'

import AppSidebar from './AppSidebar.vue'
import UserMenu from './UserMenu.vue'

const { can } = usePermission()
</script>

<template>
  <div class="flex min-h-screen bg-canvas">
    <AppSidebar />
    <div class="flex min-w-0 flex-1 flex-col">
      <header
        class="flex h-14 items-center justify-end gap-4 border-b border-default bg-surface px-8"
      >
        <UserMenu />
      </header>
      <main class="mx-auto w-full max-w-[1376px] flex-1 p-8">
        <RouterView v-slot="{ Component, route }">
          <ForbiddenPage v-if="route.meta.permission && !can(route.meta.permission)" />
          <component :is="Component" v-else />
        </RouterView>
      </main>
    </div>
  </div>
</template>
