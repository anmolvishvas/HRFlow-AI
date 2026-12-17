import { describe, expect, it } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'

import { takeLinkToken } from './linkToken'

async function at(url: string) {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: '/reset-password', component: { template: '<p />' } }],
  })
  await router.push(url)
  return router
}

describe('takeLinkToken', () => {
  it('reads a URL-safe token and clears the fragment', async () => {
    const router = await at('/reset-password#token=abc_DEF-123')
    expect(takeLinkToken(router.currentRoute.value, router)).toBe('abc_DEF-123')
    await router.isReady()
    await new Promise((resolve) => setTimeout(resolve))
    expect(router.currentRoute.value.hash).toBe('')
  })

  it.each(['', '#token=', '#token=a b', '#other=abc', `#token=${'a'.repeat(129)}`])(
    'rejects %s',
    async (hash) => {
      const router = await at(`/reset-password${hash}`)
      expect(takeLinkToken(router.currentRoute.value, router)).toBeNull()
    },
  )
})
