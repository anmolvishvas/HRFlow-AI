<script setup lang="ts">
/**
 * Accept an invite (FR-AUTH-04, API-14): check the emailed link, show which
 * organisation and email it is for, and set a password to activate the account.
 */
import { useForm } from 'vee-validate'
import { onMounted, ref } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'

import { api, ApiError, unwrap, type Schemas } from '@/api/client'
import FormAlert from '@/components/patterns/FormAlert.vue'
import HfButton from '@/components/ui/HfButton.vue'
import HfInput from '@/components/ui/HfInput.vue'
import { useServerFieldErrors } from '@/composables/useServerFieldErrors'

import { CHECK_FIELDS, describeFailure, isInvalidLink, type Failure } from './failure'
import { takeLinkToken } from './linkToken'
import { acceptInviteSchema, PASSWORD_HINT } from './schemas'

const token = takeLinkToken(useRoute(), useRouter())

const { defineField, errors, handleSubmit, isSubmitting, values } = useForm({
  validationSchema: acceptInviteSchema,
  initialValues: { password: '', confirm_password: '' },
})
const [password, passwordAttrs] = defineField('password', { validateOnModelUpdate: false })
const [confirm, confirmAttrs] = defineField('confirm_password', { validateOnModelUpdate: false })

type State = 'checking' | 'form' | 'done' | 'invalid-link' | 'unavailable'
const state = ref<State>(token ? 'checking' : 'invalid-link')
const invite = ref<Schemas['InviteDetails'] | null>(null)
// Kept until the field changes, so the blur check can't clear them (DESIGN §6.3).
const server = useServerFieldErrors(values)
const failure = ref<Failure | null>(null)
const attempt = ref(0)

function fail(value: Failure): void {
  failure.value = value
  attempt.value += 1
}

async function checkInvite(): Promise<void> {
  if (!token) {
    return
  }
  state.value = 'checking'
  failure.value = null
  try {
    invite.value = unwrap(await api.GET('/auth/invites/{token}', { params: { path: { token } } }))
    state.value = 'form'
  } catch (error) {
    // API §5.1: 404 for an unknown, used or expired invite, or an inactive organisation.
    if (error instanceof ApiError && error.status === 404) {
      state.value = 'invalid-link'
    } else {
      state.value = 'unavailable'
      fail(describeFailure(error))
    }
  }
}

const submit = handleSubmit(
  async (values) => {
    failure.value = null
    server.clear()
    try {
      unwrap(
        await api.POST('/auth/invites/accept', {
          body: { token: token ?? '', password: values.password },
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

onMounted(() => void checkInvite())
</script>

<template>
  <h1 class="text-heading text-primary">Set up your account</h1>
  <p v-if="state === 'checking'" role="status" class="mt-4 text-body text-secondary">
    Checking your invite…
  </p>
  <template v-else-if="state === 'unavailable'">
    <FormAlert v-if="failure" :key="attempt" class="mt-4" :request-id="failure.requestId">
      We couldn't check your invite. {{ failure.message }}
    </FormAlert>
    <HfButton class="mt-4 w-full" @click="checkInvite">Try again</HfButton>
  </template>
  <template v-else-if="state === 'invalid-link'">
    <FormAlert class="mt-4">
      This invite link is invalid or has expired. Ask your administrator to send a new invite.
    </FormAlert>
  </template>
  <template v-else-if="state === 'done'">
    <FormAlert tone="success" class="mt-4">Your account is ready. You can now sign in.</FormAlert>
    <p class="mt-4 text-center">
      <RouterLink :to="{ name: 'login' }" class="text-body-strong text-brand underline">
        Sign in
      </RouterLink>
    </p>
  </template>
  <template v-else>
    <p class="mt-2 text-body text-secondary">
      You have been invited to
      <span class="text-body-strong">{{ invite?.organisation_name }}</span> as
      <span class="text-body-strong">{{ invite?.email }}</span>. Choose a password to finish.
    </p>
    <FormAlert v-if="failure" :key="attempt" class="mt-4" :request-id="failure.requestId">
      {{ failure.message }}
    </FormAlert>
    <form class="mt-4 flex flex-col gap-4" novalidate @submit="submit">
      <HfInput
        v-model="password"
        label="Password"
        type="password"
        autocomplete="new-password"
        required
        :hint="PASSWORD_HINT"
        :error="errors.password ?? server.errors.value.password ?? null"
        @blur="passwordAttrs.onBlur"
      />
      <HfInput
        v-model="confirm"
        label="Confirm password"
        type="password"
        autocomplete="new-password"
        required
        :error="errors.confirm_password ?? null"
        @blur="confirmAttrs.onBlur"
      />
      <HfButton type="submit" variant="primary" :loading="isSubmitting">Create account</HfButton>
    </form>
  </template>
</template>
