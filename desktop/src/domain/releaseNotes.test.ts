import { describe, expect, it } from 'vitest';
import type { NoteSpan } from './releaseNotes';
import { parseReleaseNotes } from './releaseNotes';

const text = (value: string): NoteSpan => ({ kind: 'text', text: value });
const code = (value: string): NoteSpan => ({ kind: 'code', text: value });
const bold = (...spans: NoteSpan[]): NoteSpan => ({ kind: 'bold', spans });

describe('parseReleaseNotes', () => {
  it('reads headings, list items and paragraphs, and joins consecutive items into one list', () => {
    const notes = [
      'macOS release.',
      '',
      "### What's new",
      '- First',
      '',
      '- Second',
      '* Third',
      '1. Fourth',
      'Closing line',
    ].join('\n');

    expect(parseReleaseNotes(notes)).toEqual([
      { kind: 'paragraph', spans: [text('macOS release.')] },
      { kind: 'heading', spans: [text("What's new")] },
      { kind: 'list', items: [[text('First')], [text('Second')], [text('Third')], [text('Fourth')]] },
      { kind: 'paragraph', spans: [text('Closing line')] },
    ]);
  });

  it('marks bold text and inline code inside a line, with code allowed inside bold text', () => {
    expect(parseReleaseNotes('- **Quota** now comes from `agy`, every time')).toEqual([
      {
        kind: 'list',
        items: [[bold(text('Quota')), text(' now comes from '), code('agy'), text(', every time')]],
      },
    ]);
    expect(parseReleaseNotes('- **Quota comes from the official `agy`.** Nothing else changes')).toEqual([
      {
        kind: 'list',
        items: [
          [bold(text('Quota comes from the official '), code('agy'), text('.')), text(' Nothing else changes')],
        ],
      },
    ]);
  });

  it('reads Windows line endings and yields nothing for blank notes', () => {
    expect(parseReleaseNotes('## Fixes\r\n- One\r\n')).toEqual([
      { kind: 'heading', spans: [text('Fixes')] },
      { kind: 'list', items: [[text('One')]] },
    ]);
    expect(parseReleaseNotes(' \r\n\n ')).toEqual([]);
  });

  it('shows anything else as the text it is', () => {
    // An issue reference is not a heading, a bold line is not a list item, and markup stays text.
    expect(parseReleaseNotes('#123 fixed')).toEqual([{ kind: 'paragraph', spans: [text('#123 fixed')] }]);
    expect(parseReleaseNotes('**Full Changelog**: https://example.com/compare')).toEqual([
      { kind: 'paragraph', spans: [bold(text('Full Changelog')), text(': https://example.com/compare')] },
    ]);
    for (const line of [
      '[docs](https://example.com) <b>raw</b> *soft* **open `code',
      '2 ** 3 ** 4 and ** spaced **',
    ]) {
      expect(parseReleaseNotes(line)).toEqual([{ kind: 'paragraph', spans: [text(line)] }]);
    }
  });
});
