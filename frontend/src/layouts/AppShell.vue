<script setup lang="ts">
/**
 * App shell (DESIGN §3.1): 240 px sidebar, 56 px top bar, content with 32 px padding.
 * Role-based navigation (DESIGN §4) and the other top-bar controls (search,
 * notifications, Copilot, the full user menu) are added by the parts that build them.
 */
import { ref } from 'vue'
import { RouterLink, RouterView } from 'vue-router'

import HfButton from '@/components/ui/HfButton.vue'
import { useSessionStore } from '@/features/auth/session'

const session = useSessionStore()
const signingOut = ref(false)
const signOutFailed = ref(false)

async function signOut(): Promise<void> {
  signingOut.value = true
  signOutFailed.value = false
  try {
    await session.signOut()
  } catch {
    // The session is still open on the server; the user is told and can retry.
    signOutFailed.value = true
  } finally {
    signingOut.value = false
  }
}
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
      <header
        class="flex h-14 items-center justify-end gap-4 border-b border-default bg-surface px-8"
      >
        <p v-if="signOutFailed" role="alert" class="text-body text-danger">
          Couldn't sign out. Check your connection and try again.
        </p>
        <span v-if="session.user" class="text-body text-secondary">{{ session.user.email }}</span>
        <RouterLink :to="{ name: 'change-password' }" class="text-body-strong text-brand underline">
          Change password
        </RouterLink>
        <HfButton size="compact" :loading="signingOut" @click="signOut">Sign out</HfButton>
      </header>
      <main class="mx-auto w-full max-w-[1376px] flex-1 p-8">
        <RouterView />
      </main>
    </div>
  </div>
</template>
