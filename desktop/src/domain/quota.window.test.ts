import { describe, expect, it } from 'vitest';
import { unlistedWindowNote } from './quota';
import type { Quota } from './types';

const NOW = Date.parse('2026-11-18T00:00:00Z');
const NOTE = '官方没有给出这项额度';

const weeklyOnly: Quota = {
  state: 'ok',
  buckets: { gw: { pct: 98, reset: '2026-11-18T05:00:00Z' } },
};

describe('unlistedWindowNote', () => {
  it('explains a window the read quota leaves out, or lists without a figure', () => {
    expect(unlistedWindowNote(weeklyOnly, 'g5', NOW)).toBe(NOTE);
    expect(unlistedWindowNote(weeklyOnly, 'cw', NOW)).toBe(NOTE);
    const noFigure: Quota = { state: 'ok', buckets: { g5: { pct: -1, reset: '' } } };
    expect(unlistedWindowNote(noFigure, 'g5', NOW)).toBe(NOTE);
  });

  it('says nothing of a window that has a figure, even one that has reset since', () => {
    expect(unlistedWindowNote(weeklyOnly, 'gw', NOW)).toBeUndefined();
    const reset: Quota = { state: 'ok', buckets: { g5: { pct: 3, reset: '2026-11-17T20:00:00Z' } } };
    expect(unlistedWindowNote(reset, 'g5', NOW)).toBeUndefined();
  });

  it('says nothing while the quota has not been read', () => {
    expect(unlistedWindowNote({ state: 'unknown' }, 'g5', NOW)).toBeUndefined();
    expect(unlistedWindowNote({ state: 'timeout', buckets: {} }, 'g5', NOW)).toBeUndefined();
  });
});
