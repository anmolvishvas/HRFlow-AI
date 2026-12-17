import { describe, expect, it } from 'vitest'

import { safeRedirect } from './redirect'

describe('safeRedirect', () => {
  it('keeps a path inside the app', () => {
    expect(safeRedirect('/users?page=2')).toBe('/users?page=2')
  })

  it.each([undefined, null, ['/a'], 'https://evil.example', '//evil.example', '/\\evil.example'])(
    'falls back to home for %s',
    (value) => {
      expect(safeRedirect(value)).toBe('/')
    },
  )
})
