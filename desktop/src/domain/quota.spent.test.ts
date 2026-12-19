import { describe, expect, it } from 'vitest';
import { isSpent } from './quota';
import type { Account, QuotaKey } from './types';

const NOW = Date.parse('2026-11-18T00:00:00Z');
const LATER = '2026-11-18T05:00:00Z';
const EARLIER = '2026-11-17T20:00:00Z';

function read(pcts: Partial<Record<QuotaKey, number>>, reset = LATER): Account {
  const buckets = Object.fromEntries(Object.entries(pcts).map(([key, pct]) => [key, { pct, reset }]));
  return {
    email: 'a@gmail.com',
    auth_method: 'consumer',
    has_login: true,
    rotation_group: null,
    weight: 50,
    alias: '',
    quota: { state: 'ok', buckets },
  };
}

describe('isSpent', () => {
  it('holds when every family has a window that is used up', () => {
    expect(isSpent(read({ g5: 0, gw: 40, c5: 100, cw: 0 }), NOW)).toBe(true);
    expect(isSpent(read({ g5: 0, gw: 0, c5: 0, cw: 0 }), NOW)).toBe(true);
  });

  it('does not hold while a family can still run', () => {
    expect(isSpent(read({ g5: 0, gw: 0, c5: 30, cw: 30 }), NOW)).toBe(false);
    expect(isSpent(read({ g5: 12, gw: 12, c5: 0, cw: 0 }), NOW)).toBe(false);
  });

  it('does not count a window that has reset since it was read', () => {
    expect(isSpent(read({ g5: 0, gw: 0, c5: 0, cw: 0 }, EARLIER), NOW)).toBe(false);
  });

  it('claims nothing about a family the report does not list', () => {
    expect(isSpent(read({ g5: 0, gw: 0 }), NOW)).toBe(false);
    expect(isSpent(read({}), NOW)).toBe(false);
  });

  it('claims nothing while the quota has not been read', () => {
    const unread: Account = { ...read({ g5: 0, gw: 0, c5: 0, cw: 0 }), quota: { state: 'timeout' } };
    expect(isSpent(unread, NOW)).toBe(false);
    expect(isSpent({ ...read({ g5: 0, gw: 0, c5: 0, cw: 0 }), has_login: false }, NOW)).toBe(false);
  });
});
