import { describe, expect, it } from 'vitest'

import { toneForStatus } from './statusTone'

describe('toneForStatus', () => {
  it.each([
    ['approved', 'success'],
    ['pending', 'warning'],
    ['suspended', 'warning'],
    ['notice', 'warning'],
    ['onboarding', 'info'],
    ['rejected', 'danger'],
    ['ai_draft', 'ai'],
    ['cancelled', 'neutral'],
  ])('maps %s to %s', (status, tone) => {
    expect(toneForStatus(status)).toBe(tone)
  })

  it('falls back to neutral for unknown statuses', () => {
    expect(toneForStatus('something_new')).toBe('neutral')
  })
})
