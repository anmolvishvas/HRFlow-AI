<script setup lang="ts">
/**
 * Sign in (FR-AUTH-01, DESIGN §13). One generic message for a wrong email or
 * password, so the page never reveals which accounts exist.
 */
import { ref } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'

import { ApiError } from '@/api/client'
import FormAlert from '@/components/patterns/FormAlert.vue'
import HfButton from '@/components/ui/HfButton.vue'
import HfInput from '@/components/ui/HfInput.vue'

import { safeRedirect } from './redirect'
import { useSessionStore } from './session'

const session = useSessionStore()
const route = useRoute()
const router = useRouter()

const email = ref('')
const password = ref('')
const fieldErrors = ref<{ email?: string; password?: string }>({})
const failure = ref<{ message: string; requestId: string | null } | null>(null)
const submitting = ref(false)
// Remounts the alert on every failed attempt, so it takes focus each time.
const attempt = ref(0)
// Set by the router after a password change ended the session (router.ts).
const passwordChanged = route.query.changed === '1'

function describe(error: unknown): { message: string; requestId: string | null } {
  if (error instanceof ApiError && error.status === 401) {
    return { message: 'Email or password is incorrect.', requestId: null }
  }
  if (error instanceof ApiError && error.status === 429) {
    return {
      message: 'Too many sign-in attempts. Wait a few minutes, then try again.',
      requestId: null,
    }
  }
  return {
    message: "We couldn't sign you in right now. Try again in a moment.",
    requestId: error instanceof ApiError ? error.requestId : null,
  }
}

function showFailure(value: { message: string; requestId: string | null }): void {
  failure.value = value
  attempt.value += 1
}

async function submit(): Promise<void> {
  failure.value = null
  fieldErrors.value = {
    ...(email.value.trim() ? {} : { email: 'Enter your email address.' }),
    ...(password.value ? {} : { password: 'Enter your password.' }),
  }
  if (fieldErrors.value.email || fieldErrors.value.password) {
    showFailure({ message: 'Check the highlighted fields.', requestId: null })
    return
  }
  submitting.value = true
  try {
    await session.signIn(email.value.trim(), password.value)
    await router.replace(safeRedirect(route.query.redirect))
  } catch (error) {
    if (error instanceof ApiError && error.status === 422) {
      fieldErrors.value = error.fieldErrors()
      showFailure({ message: 'Check the highlighted fields.', requestId: null })
    } else {
      showFailure(describe(error))
    }
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <h1 class="text-heading text-primary">Sign in</h1>
  <FormAlert v-if="passwordChanged && !failure" tone="success" class="mt-4">
    Your password has been changed. Sign in with your new password.
  </FormAlert>
  <FormAlert v-if="failure" :key="attempt" class="mt-4" :request-id="failure.requestId">
    {{ failure.message }}
  </FormAlert>
  <form class="mt-4 flex flex-col gap-4" novalidate @submit.prevent="submit">
    <HfInput
      v-model="email"
      label="Email"
      type="email"
      autocomplete="username"
      required
      :error="fieldErrors.email ?? null"
    />
    <HfInput
      v-model="password"
      label="Password"
      type="password"
      autocomplete="current-password"
      required
      :error="fieldErrors.password ?? null"
    />
    <HfButton type="submit" variant="primary" :loading="submitting">Sign in</HfButton>
  </form>
  <p class="mt-4 text-center">
    <RouterLink :to="{ name: 'forgot-password' }" class="text-body-strong text-brand underline">
      Forgot your password?
    </RouterLink>
  </p>
</template>
