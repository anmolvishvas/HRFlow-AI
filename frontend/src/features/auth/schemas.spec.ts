import { describe, expect, it } from 'vitest'

import { acceptInviteSchema, forgotPasswordSchema, resetPasswordSchema } from './schemas'

describe('sign-in form rules', () => {
  it('trims and checks the email', async () => {
    expect((await forgotPasswordSchema.parse({ email: ' a@example.test ' })).value).toEqual({
      email: 'a@example.test',
    })
    expect((await forgotPasswordSchema.parse({ email: '' })).errors[0]?.errors).toEqual([
      'Enter your email address.',
    ])
  })

  it.each([
    ['a'.repeat(9), 'Use at least 10 characters.'],
    ['a'.repeat(129), 'Use at most 128 characters.'],
  ])('applies the password length policy to %#', async (password, message) => {
    const { errors } = await resetPasswordSchema.parse({
      new_password: password,
      confirm_password: password,
    })
    expect(errors).toEqual([{ path: 'new_password', errors: [message] }])
  })

  it('accepts the length bounds', async () => {
    for (const password of ['a'.repeat(10), 'a'.repeat(128)]) {
      const { errors } = await acceptInviteSchema.parse({ password, confirm_password: password })
      expect(errors).toEqual([])
    }
  })

  it('requires the confirmation to match', async () => {
    const { errors } = await acceptInviteSchema.parse({
      password: 'copper-meadow-signal',
      confirm_password: 'copper-meadow-signaL',
    })
    expect(errors).toEqual([{ path: 'confirm_password', errors: ['The passwords do not match.'] }])
  })
})
