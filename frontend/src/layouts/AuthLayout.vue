<script setup lang="ts">
/**
 * Sign-in pages (DESIGN §13): a centred card, max 400 px wide, on the canvas.
 * Account gates with long text (the privacy notice) use the form width, 720 px (DESIGN §6.1).
 */
import { RouterView, useRoute } from 'vue-router'

const route = useRoute()
</script>

<template>
  <div class="flex min-h-screen items-center justify-center bg-canvas p-4">
    <main :class="['w-full', route.meta.wide ? 'max-w-[720px]' : 'max-w-[400px]']">
      <p class="mb-6 text-center text-heading text-primary">HRFlow AI</p>
      <div class="rounded-lg border border-default bg-surface p-6">
        <RouterView />
      </div>
    </main>
  </div>
</template>
