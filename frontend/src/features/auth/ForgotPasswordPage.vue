<script setup lang="ts">
/**
 * Forgot password (FR-AUTH-05, API §5.1). The same confirmation is shown whether
 * or not the email has an account, so the page never reveals which accounts exist.
 */
import { useForm } from 'vee-validate'
import { ref } from 'vue'
import { RouterLink } from 'vue-router'

import { api, ApiError, unwrap } from '@/api/client'
import FormAlert from '@/components/patterns/FormAlert.vue'
import HfButton from '@/components/ui/HfButton.vue'
import HfInput from '@/components/ui/HfInput.vue'

import { CHECK_FIELDS, describeFailure, type Failure } from './failure'
import { forgotPasswordSchema } from './schemas'

const { defineField, errors, handleSubmit, isSubmitting, setErrors } = useForm({
  validationSchema: forgotPasswordSchema,
  initialValues: { email: '' },
})
const [email, emailAttrs] = defineField('email', { validateOnModelUpdate: false })

const sent = ref(false)
const failure = ref<Failure | null>(null)
const attempt = ref(0)

function fail(value: Failure): void {
  failure.value = value
  attempt.value += 1
}

const submit = handleSubmit(
  async (values) => {
    failure.value = null
    try {
      unwrap(await api.POST('/auth/password/forgot', { body: { email: values.email } }))
      sent.value = true
    } catch (error) {
      if (error instanceof ApiError && error.status === 422) {
        setErrors(error.fieldErrors())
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
  <h1 class="text-heading text-primary">Reset your password</h1>
  <template v-if="sent">
    <FormAlert tone="success" class="mt-4">
      If an account exists for that email, we have sent a link to reset its password. The link
      expires in 30 minutes.
    </FormAlert>
  </template>
  <template v-else>
    <p class="mt-2 text-body text-secondary">
      Enter the email you sign in with. We will send you a link to choose a new password.
    </p>
    <FormAlert v-if="failure" :key="attempt" class="mt-4" :request-id="failure.requestId">
      {{ failure.message }}
    </FormAlert>
    <form class="mt-4 flex flex-col gap-4" novalidate @submit="submit">
      <HfInput
        v-model="email"
        label="Email"
        type="email"
        autocomplete="username"
        required
        :error="errors.email ?? null"
        @blur="emailAttrs.onBlur"
      />
      <HfButton type="submit" variant="primary" :loading="isSubmitting"> Send reset link </HfButton>
    </form>
  </template>
  <p class="mt-4 text-center">
    <RouterLink :to="{ name: 'login' }" class="text-body-strong text-brand underline">
      Back to sign in
    </RouterLink>
  </p>
</template>
