/**
 * A deliberately small Markdown reader for trusted, shipped text such as the
 * privacy notice (API-15). It understands headings (#, ##, ###), paragraphs,
 * "- " lists and **bold**; anything else stays plain text. It returns data, not
 * HTML, so the page renders it with normal Vue templates and never uses v-html
 * (AGENTS §8.3). AI output needs a full sanitising renderer (ARCHITECTURE §12.3).
 */

export interface Inline {
  text: string
  strong: boolean
}

export type Block =
  | { kind: 'heading'; level: 1 | 2 | 3; inlines: Inline[] }
  | { kind: 'paragraph'; inlines: Inline[] }
  | { kind: 'list'; items: Inline[][] }

/** Splits on `**` pairs; an unpaired `**` is kept as text. */
export function parseInline(text: string): Inline[] {
  const parts = text.split('**')
  if (parts.length % 2 === 0) {
    return [{ text, strong: false }]
  }
  return parts
    .map((part, index) => ({ text: part, strong: index % 2 === 1 }))
    .filter((inline) => inline.text !== '')
}

const HEADING = /^(#{1,3}) +(.+)$/
const LIST_ITEM = /^- +(.+)$/

export function parseMarkdown(source: string): Block[] {
  const blocks: Block[] = []
  let paragraph: string[] = []
  let list: Inline[][] = []

  function flush(): void {
    if (paragraph.length) {
      blocks.push({ kind: 'paragraph', inlines: parseInline(paragraph.join(' ')) })
      paragraph = []
    }
    if (list.length) {
      blocks.push({ kind: 'list', items: list })
      list = []
    }
  }

  for (const raw of source.split(/\r?\n/)) {
    const line = raw.trim()
    const heading = HEADING.exec(line)
    const item = LIST_ITEM.exec(line)
    if (!line) {
      flush()
    } else if (heading?.[1] && heading[2]) {
      flush()
      const level = heading[1].length as 1 | 2 | 3
      blocks.push({ kind: 'heading', level, inlines: parseInline(heading[2]) })
    } else if (item?.[1]) {
      if (paragraph.length) {
        flush()
      }
      list.push(parseInline(item[1]))
    } else {
      if (list.length) {
        flush()
      }
      paragraph.push(line)
    }
  }
  flush()
  return blocks
}
