<script setup lang="ts">
/**
 * Change password (FR-AUTH-05, API §5.1), for any signed-in user. A Super Admin on
 * the bootstrap password is sent here before anything else (API-17). The change
 * ends every session of the user, this one included, so they sign in again.
 */
import { useForm } from 'vee-validate'
import { ref } from 'vue'
import { RouterLink } from 'vue-router'

import { api, ApiError, unwrap } from '@/api/client'
import FormAlert from '@/components/patterns/FormAlert.vue'
import HfButton from '@/components/ui/HfButton.vue'
import HfInput from '@/components/ui/HfInput.vue'
import { useServerFieldErrors } from '@/composables/useServerFieldErrors'

import { CHECK_FIELDS, describeFailure, type Failure } from './failure'
import { changePasswordSchema, PASSWORD_HINT } from './schemas'
import { useSessionStore } from './session'

const session = useSessionStore()
const forced = session.mustChangePassword

const { defineField, errors, handleSubmit, isSubmitting, values } = useForm({
  validationSchema: changePasswordSchema,
  initialValues: { current_password: '', new_password: '', confirm_password: '' },
})
const [current, currentAttrs] = defineField('current_password', { validateOnModelUpdate: false })
const [password, passwordAttrs] = defineField('new_password', { validateOnModelUpdate: false })
const [confirm, confirmAttrs] = defineField('confirm_password', { validateOnModelUpdate: false })

// Kept until the field changes, so the blur check can't clear them (DESIGN §6.3).
const server = useServerFieldErrors(values)
const failure = ref<Failure | null>(null)
const attempt = ref(0)
const signingOut = ref(false)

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
        await api.POST('/auth/password/change', {
          body: { current_password: values.current_password, new_password: values.new_password },
        }),
      )
      // The router sends the user to sign-in, with a confirmation.
      session.endLocally()
    } catch (error) {
      if (error instanceof ApiError && error.status === 422) {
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

async function signOut(): Promise<void> {
  signingOut.value = true
  try {
    await session.signOut()
  } catch (error) {
    fail(describeFailure(error))
  } finally {
    signingOut.value = false
  }
}
</script>

<template>
  <h1 class="text-heading text-primary">
    {{ forced ? 'Replace your temporary password' : 'Change your password' }}
  </h1>
  <p class="mt-2 text-body text-secondary">
    <template v-if="forced">
      You signed in with the password set at installation. Choose your own before you continue.
    </template>
    <template v-else>
      After the change, you will be signed out on every device, including this one.
    </template>
  </p>
  <FormAlert v-if="failure" :key="attempt" class="mt-4" :request-id="failure.requestId">
    {{ failure.message }}
  </FormAlert>
  <form class="mt-4 flex flex-col gap-4" novalidate @submit="submit">
    <HfInput
      v-model="current"
      label="Current password"
      type="password"
      autocomplete="current-password"
      required
      :error="errors.current_password ?? server.errors.value.current_password ?? null"
      @blur="currentAttrs.onBlur"
    />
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
  <p class="mt-4 text-center">
    <HfButton v-if="forced" variant="ghost" :loading="signingOut" @click="signOut">
      Sign out
    </HfButton>
    <RouterLink v-else :to="{ name: 'home' }" class="text-body-strong text-brand underline">
      Cancel
    </RouterLink>
  </p>
</template>
