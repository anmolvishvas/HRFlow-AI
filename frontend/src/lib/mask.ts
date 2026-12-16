/**
 * Masking for Restricted values (DESIGN §8.2, API §2.2). The API sends only a
 * hint (last characters); the full value is never present in list views.
 */

const MASK = '••••'

/** Renders a hint such as "4F" as "••••4F". Empty or missing hints render as the mask only. */
export function maskedHint(hint: string | null | undefined): string {
  const visible = (hint ?? '').slice(-4)
  return `${MASK}${visible}`
}
