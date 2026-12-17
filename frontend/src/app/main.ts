import '@/styles/main.css'

import { createPinia } from 'pinia'
import { createApp, watch } from 'vue'

import { useSessionStore } from '@/features/auth/session'

import App from './App.vue'
import { createAppRouter } from './router'

const app = createApp(App).use(createPinia())
const router = createAppRouter()
app.use(router)

// When a session ends mid-use (refresh refused, or signed out), leave the app pages.
const session = useSessionStore()
watch(
  () => session.status,
  (status) => {
    const route = router.currentRoute.value
    if (status === 'signed-out' && route.meta.requiresAuth) {
      const query = route.fullPath === '/' ? {} : { redirect: route.fullPath }
      void router.replace({ name: 'login', query })
    }
  },
)

app.mount('#app')
