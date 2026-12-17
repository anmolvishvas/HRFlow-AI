import '@/styles/main.css'

import { VueQueryPlugin } from '@tanstack/vue-query'
import { createPinia } from 'pinia'
import { createApp } from 'vue'

import App from './App.vue'
import { createAppQueryClient, installSessionCacheReset } from './query'
import { createAppRouter } from './router'

const app = createApp(App).use(createPinia())
const queryClient = createAppQueryClient()
installSessionCacheReset(queryClient)
app.use(VueQueryPlugin, { queryClient })
app.use(createAppRouter())
app.mount('#app')
