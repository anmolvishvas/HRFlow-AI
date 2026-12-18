<script setup lang="ts">
/**
 * Session expired (DESIGN §9.3). Shown over the current page when the session ran
 * out while the user was working: signing in again keeps the page, and anything
 * typed on it, as it was. It cannot be dismissed; the only ways out are signing in
 * as the same user or signing out.
 */
import { computed, ref } from 'vue'

import { ApiError } from '@/api/client'
import FormAlert from '@/components/patterns/FormAlert.vue'
import HfButton from '@/components/ui/HfButton.vue'
import HfDialog from '@/components/ui/HfDialog.vue'
import HfInput from '@/components/ui/HfInput.vue'

import { CHECK_FIELDS, describeSignInFailure, type Failure } from './failure'
import { useSessionStore } from './session'

const session = useSessionStore()

const open = computed(() => session.signedIn && session.expired)
// The account whose session ended; another person signs out and uses the Sign in page.
const email = computed(() => session.user?.email ?? '')
const password = ref('')
const passwordError = ref<string | null>(null)
const failure = ref<Failure | null>(null)
const submitting = ref(false)
// Remounts the alert on every failed attempt, so it takes focus each time.
const attempt = ref(0)

function showFailure(value: Failure): void {
  failure.value = value
  attempt.value += 1
}

async function submit(): Promise<void> {
  failure.value = null
  passwordError.value = password.value ? null : 'Enter your password.'
  if (passwordError.value) {
    showFailure(CHECK_FIELDS)
    return
  }
  submitting.value = true
  try {
    await session.signIn(email.value, password.value)
    password.value = ''
  } catch (error) {
    if (error instanceof ApiError && error.status === 422) {
      passwordError.value = error.fieldErrors().password ?? null
      showFailure(CHECK_FIELDS)
    } else {
      showFailure(describeSignInFailure(error))
    }
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <HfDialog
    :open="open"
    :dismissible="false"
    title="Your session has expired"
    description="Sign in again to carry on where you left off."
  >
    <FormAlert v-if="failure" :key="attempt" class="mb-4" :request-id="failure.requestId">
      {{ failure.message }}
    </FormAlert>
    <form id="session-expired" class="flex flex-col gap-4" novalidate @submit.prevent="submit">
      <p class="text-body text-secondary">
        Signed in as <span class="text-body-strong text-primary">{{ email }}</span>
      </p>
      <!-- Lets password managers match the saved account. -->
      <input type="email" :value="email" autocomplete="username" hidden readonly />
      <HfInput
        v-model="password"
        label="Password"
        type="password"
        autocomplete="current-password"
        required
        :error="passwordError"
      />
    </form>
    <template #footer>
      <HfButton @click="session.leaveExpired()">Sign out</HfButton>
      <HfButton type="submit" form="session-expired" variant="primary" :loading="submitting">
        Sign in
      </HfButton>
    </template>
  </HfDialog>
</template>
