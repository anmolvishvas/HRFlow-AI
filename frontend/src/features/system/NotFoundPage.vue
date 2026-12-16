<script setup lang="ts">
import { RouterLink } from 'vue-router'

import PageHeader from '@/components/patterns/PageHeader.vue'
</script>

<template>
  <PageHeader title="Page not found" subtitle="The page you opened does not exist." />
  <RouterLink to="/" class="text-body-strong text-brand underline">Go to home</RouterLink>
</template>
