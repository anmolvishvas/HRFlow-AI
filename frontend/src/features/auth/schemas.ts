/**
 * Form rules for the sign-in pages (DESIGN §6.3). They mirror the server's checks
 * for quick feedback only; the server is the authority, and its field errors are
 * shown on the same fields. "Too common" is checked by the server alone.
 */
import { z } from 'zod'

import { toTypedSchema } from '@/lib/typedSchema'

/** Password policy from API §12 (`core/security.py`). */
export const MIN_PASSWORD_LENGTH = 10
export const MAX_PASSWORD_LENGTH = 128

export const PASSWORD_HINT = `At least ${String(MIN_PASSWORD_LENGTH)} characters.`

const email = z
  .string()
  .trim()
  .min(1, 'Enter your email address.')
  .pipe(z.email('Enter a valid email address, like name@example.com.'))

const newPassword = z
  .string()
  .min(MIN_PASSWORD_LENGTH, `Use at least ${String(MIN_PASSWORD_LENGTH)} characters.`)
  .max(MAX_PASSWORD_LENGTH, `Use at most ${String(MAX_PASSWORD_LENGTH)} characters.`)

const confirmation = z.string().min(1, 'Enter the password again.')
const MISMATCH = { error: 'The passwords do not match.', path: ['confirm_password'] }

export const forgotPasswordSchema = toTypedSchema(z.object({ email }))

export const resetPasswordSchema = toTypedSchema(
  z
    .object({ new_password: newPassword, confirm_password: confirmation })
    .refine((v) => v.confirm_password === v.new_password, MISMATCH),
)

export const acceptInviteSchema = toTypedSchema(
  z
    .object({ password: newPassword, confirm_password: confirmation })
    .refine((v) => v.confirm_password === v.password, MISMATCH),
)

export const changePasswordSchema = toTypedSchema(
  z
    .object({
      current_password: z.string().min(1, 'Enter your current password.'),
      new_password: newPassword,
      confirm_password: confirmation,
    })
    .refine((v) => v.confirm_password === v.new_password, MISMATCH),
)
