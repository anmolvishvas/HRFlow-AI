<script setup lang="ts">
/**
 * App shell (DESIGN §3.1): 240 px sidebar, 56 px top bar, content with 32 px padding.
 * Role-based navigation (DESIGN §4) and the top-bar controls (search, notifications,
 * Copilot, user menu) are added by the phases that implement them.
 */
import { RouterLink, RouterView } from 'vue-router'
</script>

<template>
  <div class="flex min-h-screen bg-canvas">
    <aside class="w-60 shrink-0 border-r border-default bg-surface" aria-label="Main navigation">
      <div class="flex h-14 items-center px-4 text-title text-primary">HRFlow AI</div>
      <nav class="px-2">
        <RouterLink
          to="/"
          class="flex h-9 items-center rounded-sm px-3 text-body-strong text-secondary"
          active-class="bg-brand-soft text-brand"
        >
          Home
        </RouterLink>
      </nav>
    </aside>
    <div class="flex min-w-0 flex-1 flex-col">
      <header class="flex h-14 items-center border-b border-default bg-surface px-8" />
      <main class="mx-auto w-full max-w-[1376px] flex-1 p-8">
        <RouterView />
      </main>
    </div>
  </div>
</template>
