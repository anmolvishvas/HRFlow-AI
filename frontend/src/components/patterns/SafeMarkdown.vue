<script setup lang="ts">
/**
 * Renders trusted Markdown (see `lib/markdown.ts`) with plain elements, without
 * v-html. Headings start one level below the page's h1 (DESIGN §12 semantics).
 */
import { computed } from 'vue'

import { parseMarkdown } from '@/lib/markdown'

const props = defineProps<{ source: string }>()

const blocks = computed(() => parseMarkdown(props.source))

const HEADING_TAGS = { 1: 'h2', 2: 'h3', 3: 'h4' } as const
const HEADING_CLASSES = { 1: 'text-heading', 2: 'text-title', 3: 'text-body-strong' } as const
</script>

<template>
  <div class="flex flex-col gap-3 text-body text-primary">
    <template v-for="(block, index) in blocks" :key="index">
      <component
        :is="HEADING_TAGS[block.level]"
        v-if="block.kind === 'heading'"
        :class="[HEADING_CLASSES[block.level], 'mt-2']"
      >
        <template v-for="(inline, i) in block.inlines" :key="i">{{ inline.text }}</template>
      </component>
      <p v-else-if="block.kind === 'paragraph'">
        <template v-for="(inline, i) in block.inlines" :key="i">
          <strong v-if="inline.strong" class="font-semibold">{{ inline.text }}</strong>
          <template v-else>{{ inline.text }}</template>
        </template>
      </p>
      <ul v-else class="flex list-disc flex-col gap-2 pl-5">
        <li v-for="(item, itemIndex) in block.items" :key="itemIndex">
          <template v-for="(inline, i) in item" :key="i">
            <strong v-if="inline.strong" class="font-semibold">{{ inline.text }}</strong>
            <template v-else>{{ inline.text }}</template>
          </template>
        </li>
      </ul>
    </template>
  </div>
</template>
