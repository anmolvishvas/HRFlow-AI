/**
 * Create-tenant rules. They mirror `CreateTenantRequest` for quick feedback only;
 * the server is the authority (taken slugs and emails are its 409s).
 */
import { z } from 'zod'

import { toTypedSchema } from '@/lib/typedSchema'

export const SLUG_HINT = '3–40 lowercase letters, digits or hyphens. It cannot be changed later.'

export const createTenantSchema = toTypedSchema(
  z.object({
    name: z
      .string()
      .trim()
      .min(2, 'Use at least 2 characters.')
      .max(120, 'Use at most 120 characters.'),
    slug: z
      .string()
      .trim()
      .regex(/^[a-z0-9-]{3,40}$/, 'Use 3–40 lowercase letters, digits or hyphens.'),
    admin_email: z
      .string()
      .trim()
      .min(1, 'Enter the email address of the first Org Admin.')
      .max(254, 'Use at most 254 characters.')
      .pipe(z.email('Enter a valid email address, like name@example.com.')),
  }),
)
