/**
 * Reading a release description for display: a few Markdown forms become a small structure of plain
 * text, so whatever a release says can never inject markup or links into the app.
 *
 * [INPUT] 无项目内依赖
 * [OUTPUT]
 * - NoteSpan / NoteBlock: 发布说明的显示结构
 * - parseReleaseNotes: 把发布说明解析为标题、列表与段落
 * [POS] 发布说明解析。只认 `#` 标题、`-` / `*` / `1.` 列表、**加粗** 与 `行内代码`，其余写法按原文显示。
 */

/** Bold text may contain code; nothing else nests. */
export type NoteSpan =
  | { kind: 'text' | 'code'; text: string }
  | { kind: 'bold'; spans: NoteSpan[] };

export type NoteBlock =
  | { kind: 'heading' | 'paragraph'; spans: NoteSpan[] }
  | { kind: 'list'; items: NoteSpan[][] };

const HEADING = /^#{1,6}\s+(.+)$/;
const LIST_ITEM = /^(?:[-*]|\d+\.)\s+(.+)$/;
// Like Markdown, emphasis hugs its text: `** x **` and `2 ** 3 ** 4` stay as written.
const EMPHASIS = /\*\*(\S(?:.*?\S)?)\*\*|`([^`]+)`/g;

function parseSpans(line: string): NoteSpan[] {
  const spans: NoteSpan[] = [];
  let end = 0;
  for (const match of line.matchAll(EMPHASIS)) {
    if (match.index > end) spans.push({ kind: 'text', text: line.slice(end, match.index) });
    const bold = match[1];
    spans.push(bold === undefined ? { kind: 'code', text: match[2] ?? '' } : { kind: 'bold', spans: parseSpans(bold) });
    end = match.index + match[0].length;
  }
  if (end < line.length) spans.push({ kind: 'text', text: line.slice(end) });
  return spans;
}

/** Blank lines only separate; consecutive list items form one list. */
export function parseReleaseNotes(notes: string): NoteBlock[] {
  const blocks: NoteBlock[] = [];
  for (const raw of notes.split('\n')) {
    const line = raw.trim();
    const heading = HEADING.exec(line)?.[1];
    const item = LIST_ITEM.exec(line)?.[1];
    const last = blocks.at(-1);
    if (heading !== undefined) {
      blocks.push({ kind: 'heading', spans: parseSpans(heading) });
    } else if (item !== undefined) {
      if (last?.kind === 'list') last.items.push(parseSpans(item));
      else blocks.push({ kind: 'list', items: [parseSpans(item)] });
    } else if (line !== '') {
      blocks.push({ kind: 'paragraph', spans: parseSpans(line) });
    }
  }
  return blocks;
}
