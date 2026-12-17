/**
 * Lets VeeValidate 4 validate with a Zod 4 schema, through VeeValidate's public
 * `TypedSchema` interface. `@vee-validate/zod` supports only Zod 3, which has an
 * open high-severity advisory (GHSA-mrhx-c7xc-m3w5) fixed only in Zod 4.6.6.
 */
import type { TypedSchema, TypedSchemaError } from 'vee-validate'
import type { z } from 'zod'

/** VeeValidate's field path: `a.b` for keys, `a[0]` for array indexes. */
function fieldPath(path: readonly PropertyKey[]): string {
  return path
    .map((key, index) =>
      typeof key === 'number' ? `[${String(key)}]` : `${index ? '.' : ''}${String(key)}`,
    )
    .join('')
}

export function toTypedSchema<S extends z.ZodType>(
  schema: S,
): TypedSchema<z.input<S>, z.output<S>> {
  return {
    __type: 'VVTypedSchema',
    async parse(values) {
      const result = await schema.safeParseAsync(values)
      if (result.success) {
        return { value: result.data, errors: [] }
      }
      const byPath = new Map<string, string[]>()
      for (const issue of result.error.issues) {
        const path = fieldPath(issue.path)
        byPath.set(path, [...(byPath.get(path) ?? []), issue.message])
      }
      const errors: TypedSchemaError[] = [...byPath].map(([path, messages]) => ({
        path,
        errors: messages,
      }))
      return { errors }
    },
  }
}
