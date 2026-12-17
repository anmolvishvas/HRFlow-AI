import { describe, expect, it } from 'vitest'
import { z } from 'zod'

import { toTypedSchema } from './typedSchema'

describe('toTypedSchema', () => {
  it('returns the parsed value when the input is valid', async () => {
    const schema = toTypedSchema(z.object({ email: z.string().trim() }))
    expect(await schema.parse({ email: ' a@example.test ' })).toEqual({
      value: { email: 'a@example.test' },
      errors: [],
    })
  })

  it('groups messages by VeeValidate field path', async () => {
    const schema = toTypedSchema(
      z.object({
        password: z.string().min(10, 'Too short.').regex(/\d/, 'Needs a digit.'),
        items: z.array(z.object({ name: z.string().min(1, 'Required.') })),
      }),
    )
    const { value, errors } = await schema.parse({ password: 'abc', items: [{ name: '' }] })
    expect(value).toBeUndefined()
    expect(errors).toEqual([
      { path: 'password', errors: ['Too short.', 'Needs a digit.'] },
      { path: 'items[0].name', errors: ['Required.'] },
    ])
  })
})
