<script setup lang="ts">
import { RouterView } from 'vue-router'

import SessionExpiredDialog from '@/features/auth/SessionExpiredDialog.vue'
</script>

<template>
  <RouterView />
  <SessionExpiredDialog />
</template>
