<script setup lang="ts">
/**
 * Privacy notice gate (FR-CMP-01, API §3.2 step 4, API-15). A tenant user reads and
 * acknowledges the current notice before using the app; afterwards it stays readable.
 */
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { api, ApiError, unwrap, type Schemas } from '@/api/client'
import FormAlert from '@/components/patterns/FormAlert.vue'
import SafeMarkdown from '@/components/patterns/SafeMarkdown.vue'
import HfButton from '@/components/ui/HfButton.vue'

import { describeFailure, type Failure } from './failure'
import { safeRedirect } from './redirect'
import { useSessionStore } from './session'

const session = useSessionStore()
const route = useRoute()
const router = useRouter()

const notice = ref<Schemas['PrivacyNotice'] | null>(null)
const loading = ref(true)
const loadFailure = ref<Failure | null>(null)
const failure = ref<Failure | null>(null)
const attempt = ref(0)
const acknowledging = ref(false)
const signingOut = ref(false)

// The notice text starts with its own title; the page heading already shows it.
const body = computed(() => notice.value?.body.replace(/^# [^\n]*\n+/, '') ?? '')

function fail(value: Failure): void {
  failure.value = value
  attempt.value += 1
}

async function load(): Promise<void> {
  loading.value = true
  loadFailure.value = null
  try {
    notice.value = unwrap(await api.GET('/privacy-notice'))
  } catch (error) {
    loadFailure.value = describeFailure(error)
  } finally {
    loading.value = false
  }
}

async function acknowledge(): Promise<void> {
  if (!notice.value) {
    return
  }
  acknowledging.value = true
  failure.value = null
  try {
    unwrap(
      await api.POST('/privacy-notice/acknowledge', {
        body: { notice_version: notice.value.version },
      }),
    )
    await session.loadMe()
    await router.replace(safeRedirect(route.query.redirect))
  } catch (error) {
    if (error instanceof ApiError && error.status === 409) {
      // API-15: a newer notice was released while this one was open.
      await load()
      fail({ message: 'The notice has just been updated. Read the new version.', requestId: null })
    } else {
      fail(describeFailure(error))
    }
  } finally {
    acknowledging.value = false
  }
}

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

onMounted(() => void load())
</script>

<template>
  <h1 class="text-heading text-primary">Privacy notice</h1>
  <p v-if="loading" role="status" class="mt-4 text-body text-secondary">Loading the notice…</p>
  <template v-else-if="loadFailure">
    <FormAlert class="mt-4" :request-id="loadFailure.requestId">
      We couldn't load the privacy notice. {{ loadFailure.message }}
    </FormAlert>
    <HfButton class="mt-4" @click="load">Try again</HfButton>
  </template>
  <template v-else-if="notice">
    <p class="mt-1 text-caption text-secondary">
      Version {{ notice.version }}
      <template v-if="notice.acknowledged_at"> · You have acknowledged this version</template>
    </p>
    <FormAlert v-if="failure" :key="attempt" class="mt-4" :request-id="failure.requestId">
      {{ failure.message }}
    </FormAlert>
    <SafeMarkdown class="mt-4" :source="body" />
    <div class="mt-6 flex items-center justify-end gap-2">
      <template v-if="session.mustAcknowledgeNotice">
        <HfButton :loading="signingOut" @click="signOut">Sign out</HfButton>
        <HfButton variant="primary" :loading="acknowledging" @click="acknowledge">
          Acknowledge and continue
        </HfButton>
      </template>
      <HfButton v-else variant="primary" @click="router.replace({ name: 'home' })">
        Go to Home
      </HfButton>
    </div>
  </template>
</template>
