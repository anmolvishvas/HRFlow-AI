import { describe, expect, it } from 'vitest'

import { maskedHint } from './mask'

describe('maskedHint', () => {
  it('shows at most the last four characters', () => {
    expect(maskedHint('ABCDE1234F')).toBe('••••234F')
    expect(maskedHint('4F')).toBe('••••4F')
  })

  it('renders only the mask when there is no hint', () => {
    expect(maskedHint(null)).toBe('••••')
  })
})
