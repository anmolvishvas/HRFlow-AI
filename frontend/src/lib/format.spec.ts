import { describe, expect, it } from 'vitest'

import { formatDate, formatMoney, formatTime } from './format'

describe('formatMoney', () => {
  it('uses Indian grouping and the rupee symbol', () => {
    expect(formatMoney('110000.5')).toBe('₹1,10,000.50')
  })

  it('keeps precision beyond float range without conversion', () => {
    expect(formatMoney('12345678901234.25')).toBe('₹1,23,45,67,89,01,234.25')
  })

  it('rejects non-decimal input', () => {
    expect(() => formatMoney('1e5')).toThrow()
  })
})

describe('formatDate', () => {
  it('formats calendar dates without time zone shift', () => {
    expect(formatDate('2026-12-12')).toBe('12 Dec 2026')
  })

  it('rejects other formats', () => {
    expect(() => formatDate('12/12/2026')).toThrow()
  })
})

describe('formatTime', () => {
  it('uses 24-hour time in the organisation time zone', () => {
    expect(formatTime('2026-12-12T03:42:00Z', 'Asia/Kolkata')).toBe('09:12')
  })
})
