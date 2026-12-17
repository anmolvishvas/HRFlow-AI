<script setup lang="ts">
/**
 * Confirms suspending or reactivating a tenant (DESIGN §5.11: the dialog names the
 * action and the object; the button repeats the verb). Suspension signs every user
 * of the tenant out at once (API-18).
 */
import { computed, ref, watch } from 'vue'

import FormAlert from '@/components/patterns/FormAlert.vue'
import HfButton from '@/components/ui/HfButton.vue'
import HfDialog from '@/components/ui/HfDialog.vue'
import { describeFailure, type Failure } from '@/features/auth/failure'

import { useSetTenantStatus, type Tenant } from './useTenants'

const props = defineProps<{ tenant: Tenant | null }>()
const open = defineModel<boolean>('open', { required: true })
const emit = defineEmits<{ changed: [tenant: Tenant] }>()

const setStatus = useSetTenantStatus()
const failure = ref<Failure | null>(null)
const attempt = ref(0)
const suspending = computed(() => props.tenant?.status === 'active')

const copy = computed(() => {
  const name = props.tenant?.name ?? ''
  return suspending.value
    ? {
        title: `Suspend ${name}?`,
        description:
          "Its users are signed out at once and can't sign in until the tenant is reactivated. Its data is kept.",
        action: 'Suspend tenant',
      }
    : {
        title: `Reactivate ${name}?`,
        description: 'Its users can sign in again.',
        action: 'Reactivate tenant',
      }
})

watch(open, (isOpen) => {
  if (isOpen) {
    failure.value = null
  }
})

async function confirm(): Promise<void> {
  if (!props.tenant) {
    return
  }
  failure.value = null
  try {
    const tenant = await setStatus.mutateAsync({
      id: props.tenant.id,
      status: suspending.value ? 'suspended' : 'active',
    })
    open.value = false
    emit('changed', tenant)
  } catch (error) {
    failure.value = describeFailure(error)
    attempt.value += 1
  }
}
</script>

<template>
  <HfDialog v-model:open="open" :title="copy.title" :description="copy.description">
    <FormAlert v-if="failure" :key="attempt" :request-id="failure.requestId">{{
      failure.message
    }}</FormAlert>
    <template #footer>
      <HfButton @click="open = false">Cancel</HfButton>
      <HfButton
        :variant="suspending ? 'danger' : 'primary'"
        :loading="setStatus.isPending.value"
        @click="confirm"
      >
        {{ copy.action }}
      </HfButton>
    </template>
  </HfDialog>
</template>
