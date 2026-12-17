import { describe, expect, it } from 'vitest'

import { parseInline, parseMarkdown } from './markdown'

describe('parseMarkdown', () => {
  it('reads headings, paragraphs, lists and bold text', () => {
    const blocks = parseMarkdown(
      [
        '# Notice',
        '',
        'First line',
        'continues here.',
        '',
        '## Data',
        '- **Account**: email',
        '- Roles',
      ].join('\n'),
    )
    expect(blocks).toEqual([
      { kind: 'heading', level: 1, inlines: [{ text: 'Notice', strong: false }] },
      { kind: 'paragraph', inlines: [{ text: 'First line continues here.', strong: false }] },
      { kind: 'heading', level: 2, inlines: [{ text: 'Data', strong: false }] },
      {
        kind: 'list',
        items: [
          [
            { text: 'Account', strong: true },
            { text: ': email', strong: false },
          ],
          [{ text: 'Roles', strong: false }],
        ],
      },
    ])
  })

  it('keeps markup it does not understand as plain text', () => {
    expect(parseMarkdown('<script>alert(1)</script> [link](https://x.example)')).toEqual([
      {
        kind: 'paragraph',
        inlines: [{ text: '<script>alert(1)</script> [link](https://x.example)', strong: false }],
      },
    ])
  })

  it('separates a list from a following paragraph', () => {
    expect(parseMarkdown('- one\nAfter').map((block) => block.kind)).toEqual(['list', 'paragraph'])
  })
})

describe('parseInline', () => {
  it('keeps an unpaired ** as text', () => {
    expect(parseInline('a ** b')).toEqual([{ text: 'a ** b', strong: false }])
  })
})
