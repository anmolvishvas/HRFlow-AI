<script setup lang="ts">
/**
 * Sign in (FR-AUTH-01, DESIGN §13). One generic message for a wrong email or
 * password, so the page never reveals which accounts exist.
 */
import { nextTick, ref, useTemplateRef } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { ApiError } from '@/api/client'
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
const summary = useTemplateRef<HTMLElement>('summary')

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

async function showFailure(value: { message: string; requestId: string | null }): Promise<void> {
  failure.value = value
  await nextTick()
  summary.value?.focus()
}

async function submit(): Promise<void> {
  failure.value = null
  fieldErrors.value = {
    ...(email.value.trim() ? {} : { email: 'Enter your email address.' }),
    ...(password.value ? {} : { password: 'Enter your password.' }),
  }
  if (fieldErrors.value.email || fieldErrors.value.password) {
    await showFailure({ message: 'Check the highlighted fields.', requestId: null })
    return
  }
  submitting.value = true
  try {
    await session.signIn(email.value.trim(), password.value)
    await router.replace(safeRedirect(route.query.redirect))
  } catch (error) {
    if (error instanceof ApiError && error.status === 422) {
      fieldErrors.value = error.fieldErrors()
      await showFailure({ message: 'Check the highlighted fields.', requestId: null })
    } else {
      await showFailure(describe(error))
    }
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <h1 class="text-heading text-primary">Sign in</h1>
  <div
    v-if="failure"
    ref="summary"
    role="alert"
    tabindex="-1"
    class="mt-4 rounded-md bg-danger-soft px-3 py-2 text-body text-danger"
  >
    <p>{{ failure.message }}</p>
    <p v-if="failure.requestId" class="mt-1 font-mono text-caption">
      Request ID: {{ failure.requestId }}
    </p>
  </div>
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
</template>
