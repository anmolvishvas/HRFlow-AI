/**
 * Display formatters (DESIGN §2.4): Indian number formatting with ₹, dates as
 * "12 Dec 2026", 24-hour times in the organisation's time zone.
 * Money arrives from the API as a decimal string (API §2.2) and is never
 * converted to a JavaScript number for arithmetic.
 */

const DECIMAL_PATTERN = /^-?\d+(\.\d+)?$/

const moneyFormatter = new Intl.NumberFormat('en-IN', {
  style: 'currency',
  currency: 'INR',
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
})

/** Formats a decimal string such as "110000.50" as "₹1,10,000.50". */
export function formatMoney(amount: string): string {
  if (!DECIMAL_PATTERN.test(amount)) {
    throw new Error('formatMoney expects a decimal string')
  }
  // Intl formats numeric strings exactly, without float conversion.
  return moneyFormatter.format(amount as Intl.StringNumericLiteral)
}

/** Formats a calendar date "YYYY-MM-DD" as "12 Dec 2026" (no time zone shift). */
export function formatDate(isoDate: string): string {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(isoDate)
  if (!match) {
    throw new Error('formatDate expects YYYY-MM-DD')
  }
  const [, year, month, day] = match
  const date = new Date(Date.UTC(Number(year), Number(month) - 1, Number(day)))
  return new Intl.DateTimeFormat('en-GB', {
    day: 'numeric',
    month: 'short',
    year: 'numeric',
    timeZone: 'UTC',
  }).format(date)
}

/** Formats an RFC 3339 timestamp as a 24-hour "09:12" time in the given IANA time zone. */
export function formatTime(timestamp: string, timeZone: string): string {
  return new Intl.DateTimeFormat('en-GB', {
    hour: '2-digit',
    minute: '2-digit',
    hourCycle: 'h23',
    timeZone,
  }).format(new Date(timestamp))
}
