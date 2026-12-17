<script setup lang="ts">
/** Sign-in pages (DESIGN §13): a centred card, max 400 px wide, on the canvas. */
import { RouterView } from 'vue-router'
</script>

<template>
  <div class="flex min-h-screen items-center justify-center bg-canvas p-4">
    <main class="w-full max-w-[400px]">
      <p class="mb-6 text-center text-heading text-primary">HRFlow AI</p>
      <div class="rounded-lg border border-default bg-surface p-6">
        <RouterView />
      </div>
    </main>
  </div>
</template>
