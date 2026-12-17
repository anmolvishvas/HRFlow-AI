<script setup lang="ts">
/**
 * Create tenant (FR-AUTH-11): a short task, so a modal (DESIGN §3.2). The server
 * creates the organisation and emails the first Org Admin an invite; a taken slug
 * or email is a 409 that creates nothing (API-18).
 */
import { useForm } from 'vee-validate'
import { ref, watch } from 'vue'

import { ApiError } from '@/api/client'
import FormAlert from '@/components/patterns/FormAlert.vue'
import HfButton from '@/components/ui/HfButton.vue'
import HfDialog from '@/components/ui/HfDialog.vue'
import HfInput from '@/components/ui/HfInput.vue'
import { useServerFieldErrors } from '@/composables/useServerFieldErrors'
import { CHECK_FIELDS, describeFailure, type Failure } from '@/features/auth/failure'

import { createTenantSchema, SLUG_HINT } from './schemas'
import { useCreateTenant, type Tenant } from './useTenants'

const open = defineModel<boolean>('open', { required: true })
const emit = defineEmits<{ created: [tenant: Tenant, adminEmail: string] }>()

const { defineField, errors, handleSubmit, isSubmitting, resetForm, values } = useForm({
  validationSchema: createTenantSchema,
  initialValues: { name: '', slug: '', admin_email: '' },
})
const [name, nameAttrs] = defineField('name', { validateOnModelUpdate: false })
const [slug, slugAttrs] = defineField('slug', { validateOnModelUpdate: false })
const [email, emailAttrs] = defineField('admin_email', { validateOnModelUpdate: false })

const server = useServerFieldErrors(values)
const create = useCreateTenant()
const failure = ref<Failure | null>(null)
const attempt = ref(0)

function fail(value: Failure): void {
  failure.value = value
  attempt.value += 1
}

// Each opening starts from an empty form.
watch(open, (isOpen) => {
  if (isOpen) {
    resetForm()
    server.clear()
    failure.value = null
  }
})

const submit = handleSubmit(
  async (values) => {
    failure.value = null
    server.clear()
    try {
      const tenant = await create.mutateAsync(values)
      open.value = false
      emit('created', tenant, values.admin_email)
    } catch (error) {
      if (error instanceof ApiError && error.status === 409) {
        // The server says which value is taken; nothing was created.
        fail({ message: error.problem?.detail ?? 'This tenant already exists.', requestId: null })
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
  <HfDialog
    v-model:open="open"
    title="Create tenant"
    description="The first Org Admin gets an email invite to set their password."
  >
    <form id="create-tenant" class="flex flex-col gap-4" novalidate @submit="submit">
      <FormAlert v-if="failure" :key="attempt" :request-id="failure.requestId">
        {{ failure.message }}
      </FormAlert>
      <HfInput
        v-model="name"
        label="Organisation name"
        required
        :error="errors.name ?? server.errors.value.name ?? null"
        @blur="nameAttrs.onBlur"
      />
      <HfInput
        v-model="slug"
        label="Slug"
        required
        :hint="SLUG_HINT"
        :error="errors.slug ?? server.errors.value.slug ?? null"
        @blur="slugAttrs.onBlur"
      />
      <HfInput
        v-model="email"
        label="First Org Admin's email"
        type="email"
        required
        :error="errors.admin_email ?? server.errors.value.admin_email ?? null"
        @blur="emailAttrs.onBlur"
      />
    </form>
    <template #footer>
      <HfButton @click="open = false">Cancel</HfButton>
      <HfButton type="submit" form="create-tenant" variant="primary" :loading="isSubmitting">
        Create tenant
      </HfButton>
    </template>
  </HfDialog>
</template>
