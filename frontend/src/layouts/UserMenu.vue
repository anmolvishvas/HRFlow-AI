<script setup lang="ts">
/**
 * User menu in the top bar (DESIGN §3.1). Names arrive with employee records
 * (Phase 4), so the email identifies the user for now.
 */
import { ChevronDown } from '@lucide/vue'
import {
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuPortal,
  DropdownMenuRoot,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from 'reka-ui'
import { computed, ref } from 'vue'
import { useRouter } from 'vue-router'

import { useSessionStore, type Me } from '@/features/auth/session'

const ROLE_LABELS: Record<Me['roles'][number], string> = {
  super_admin: 'Super Admin',
  org_admin: 'Org Admin',
  hr_manager: 'HR Manager',
  recruiter: 'Recruiter',
  manager: 'Manager',
  employee: 'Employee',
}

const session = useSessionStore()
const router = useRouter()
const signOutFailed = ref(false)

const roles = computed(() => session.user?.roles.map((role) => ROLE_LABELS[role]).join(', ') ?? '')

async function signOut(): Promise<void> {
  signOutFailed.value = false
  try {
    await session.signOut()
  } catch {
    // The session is still open on the server; the user is told and can retry.
    signOutFailed.value = true
  }
}
</script>

<template>
  <div class="flex items-center gap-4">
    <p v-if="signOutFailed" role="alert" class="text-body text-danger">
      Couldn't sign out. Check your connection and try again.
    </p>
    <DropdownMenuRoot>
      <DropdownMenuTrigger
        class="flex h-10 items-center gap-2 rounded-md px-3 text-left hover:bg-subtle"
      >
        <span class="flex flex-col">
          <span class="text-body-strong text-primary">{{ session.user?.email }}</span>
          <span class="text-caption text-secondary">{{ roles }}</span>
        </span>
        <ChevronDown :size="16" :stroke-width="1.5" aria-hidden="true" />
      </DropdownMenuTrigger>
      <DropdownMenuPortal>
        <DropdownMenuContent
          align="end"
          :side-offset="4"
          class="min-w-56 rounded-md border border-default bg-surface p-1 shadow-overlay"
        >
          <DropdownMenuLabel class="px-3 py-2 text-caption text-secondary">
            {{ session.user?.organisation?.name ?? 'Platform console' }}
          </DropdownMenuLabel>
          <DropdownMenuSeparator class="my-1 h-px bg-default" />
          <DropdownMenuItem
            class="flex h-9 cursor-pointer items-center rounded-sm px-3 text-body text-primary outline-none data-highlighted:bg-subtle"
            @select="router.push({ name: 'change-password' })"
          >
            Change password
          </DropdownMenuItem>
          <DropdownMenuItem
            class="flex h-9 cursor-pointer items-center rounded-sm px-3 text-body text-primary outline-none data-highlighted:bg-subtle"
            @select="signOut"
          >
            Sign out
          </DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenuPortal>
    </DropdownMenuRoot>
  </div>
</template>
