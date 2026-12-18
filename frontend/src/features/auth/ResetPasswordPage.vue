<script setup lang="ts">
/**
 * Choose a new password from an emailed link (FR-AUTH-05, API-13). The token comes
 * from the URL fragment. A reset ends every session, so the user signs in again.
 */
import { useForm } from 'vee-validate'
import { ref } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'

import { api, ApiError, unwrap } from '@/api/client'
import FormAlert from '@/components/patterns/FormAlert.vue'
import HfButton from '@/components/ui/HfButton.vue'
import HfInput from '@/components/ui/HfInput.vue'
import { useServerFieldErrors } from '@/composables/useServerFieldErrors'

import { CHECK_FIELDS, describeFailure, isInvalidLink, type Failure } from './failure'
import { takeLinkToken } from './linkToken'
import { PASSWORD_HINT, resetPasswordSchema } from './schemas'

const token = takeLinkToken(useRoute(), useRouter())

const { defineField, errors, handleSubmit, isSubmitting, values } = useForm({
  validationSchema: resetPasswordSchema,
  initialValues: { new_password: '', confirm_password: '' },
})
const [password, passwordAttrs] = defineField('new_password', { validateOnModelUpdate: false })
const [confirm, confirmAttrs] = defineField('confirm_password', { validateOnModelUpdate: false })

const state = ref<'form' | 'done' | 'invalid-link'>(token ? 'form' : 'invalid-link')
// Kept until the field changes, so the blur check can't clear them (DESIGN §6.3).
const server = useServerFieldErrors(values)
const failure = ref<Failure | null>(null)
const attempt = ref(0)

function fail(value: Failure): void {
  failure.value = value
  attempt.value += 1
}

const submit = handleSubmit(
  async (values) => {
    failure.value = null
    server.clear()
    try {
      unwrap(
        await api.POST('/auth/password/reset', {
          body: { token: token ?? '', new_password: values.new_password },
        }),
      )
      state.value = 'done'
    } catch (error) {
      if (isInvalidLink(error)) {
        state.value = 'invalid-link'
      } else if (error instanceof ApiError && error.status === 422) {
        server.set(error.fieldErrors())
        fail(CHECK_FIELDS)
      } else {
        fail(describeFailure(error))
      }
    }
  },
  () => {
    fail(CHECK_FIELDS)
  },
)
</script>

<template>
  <h1 class="text-heading text-primary">Choose a new password</h1>
  <template v-if="state === 'done'">
    <FormAlert tone="success" class="mt-4">
      Your password has been changed. For your security, you have been signed out everywhere.
    </FormAlert>
    <p class="mt-4 text-center">
      <RouterLink :to="{ name: 'login' }" class="text-body-strong text-brand underline">
        Sign in
      </RouterLink>
    </p>
  </template>
  <template v-else-if="state === 'invalid-link'">
    <FormAlert class="mt-4">
      This link is invalid or has expired. Reset links work once, for 30 minutes.
    </FormAlert>
    <p class="mt-4 text-center">
      <RouterLink :to="{ name: 'forgot-password' }" class="text-body-strong text-brand underline">
        Ask for a new link
      </RouterLink>
    </p>
  </template>
  <template v-else>
    <FormAlert v-if="failure" :key="attempt" class="mt-4" :request-id="failure.requestId">
      {{ failure.message }}
    </FormAlert>
    <form class="mt-4 flex flex-col gap-4" novalidate @submit="submit">
      <HfInput
        v-model="password"
        label="New password"
        type="password"
        autocomplete="new-password"
        required
        :hint="PASSWORD_HINT"
        :error="errors.new_password ?? server.errors.value.new_password ?? null"
        @blur="passwordAttrs.onBlur"
      />
      <HfInput
        v-model="confirm"
        label="Confirm new password"
        type="password"
        autocomplete="new-password"
        required
        :error="errors.confirm_password ?? null"
        @blur="confirmAttrs.onBlur"
      />
      <HfButton type="submit" variant="primary" :loading="isSubmitting">Change password</HfButton>
    </form>
  </template>
</template>
