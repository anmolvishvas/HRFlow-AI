<script setup lang="ts">
/** 403 state (DESIGN §9.3). It never says what the page holds. */
import { RouterLink } from 'vue-router'

import PageHeader from '@/components/patterns/PageHeader.vue'
</script>

<template>
  <PageHeader
    title="You don't have access to this page."
    subtitle="If you think you should, contact your administrator."
  />
  <RouterLink :to="{ name: 'home' }" class="text-body-strong text-brand underline">
    Go to Home
  </RouterLink>
</template>
