import { describe, expect, it } from 'vitest';
import { autoPick, bestAccount } from './quota';
import type { Account, Family, Quota, QuotaKey } from './types';

const NOW = Date.parse('2026-11-18T00:00:00Z');
const LATER = '2026-11-18T05:00:00Z';
const GROUP = 'Pro';

function bucket(pct: number, hours: number | null): { pct: number; reset: string } {
  return {
    pct,
    reset: hours === null ? '' : new Date(NOW + hours * 3_600_000).toISOString(),
  };
}

function quota(pcts: Partial<Record<QuotaKey, number>>, reset = LATER): Quota {
  const buckets = Object.fromEntries(
    Object.entries(pcts).map(([key, pct]) => [key, { pct, reset }]),
  );
  return { state: 'ok', buckets };
}

function account(email: string, overrides: Partial<Account> = {}): Account {
  return {
    email,
    auth_method: 'consumer',
    has_login: true,
    rotation_group: GROUP,
    weight: 50,
    alias: '',
    quota: quota({ gw: 100, g5: 100, cw: 100, c5: 100 }),
    ...overrides,
  };
}

describe('autoPick', () => {
  const low = account('low', { quota: quota({ gw: 90, g5: 10, cw: 90, c5: 90 }) });
  const high = account('high', { quota: quota({ gw: 70, g5: 70, cw: 70, c5: 70 }) });

  it('prefers the group member with the most left in the family', () => {
    expect(autoPick([low, high], GROUP, 'gemini', NOW)?.email).toBe('high');
    expect(autoPick([low, high], GROUP, 'claude', NOW)?.email).toBe('low');
  });

  it('prefers a heavier account over one with more quota or an earlier reset', () => {
    const heavy = account('heavy', {
      weight: 80,
      quota: quota({ gw: 30, g5: 30, cw: 30, c5: 30 }),
    });
    const soon = account('soon', {
      quota: { state: 'ok', buckets: { gw: bucket(90, 1), g5: bucket(90, 1) } },
    });

    expect(autoPick([soon, heavy], GROUP, 'gemini', NOW)?.email).toBe('heavy');
  });

  it('uses quota whose bottleneck window resets soon while it is still there', () => {
    const soon = account('soon', {
      quota: { state: 'ok', buckets: { gw: bucket(40, 1), g5: bucket(40, 1) } },
    });
    const later = account('later', {
      quota: { state: 'ok', buckets: { gw: bucket(90, 72), g5: bucket(90, 72) } },
    });

    expect(autoPick([later, soon], GROUP, 'gemini', NOW)?.email).toBe('soon');
  });

  it('keeps a far reset with little quota behind one with more quota', () => {
    const little = account('little', {
      quota: { state: 'ok', buckets: { gw: bucket(21, 100), g5: bucket(21, 100) } },
    });
    const plenty = account('plenty', {
      quota: { state: 'ok', buckets: { gw: bucket(90, 101), g5: bucket(90, 101) } },
    });

    expect(autoPick([little, plenty], GROUP, 'gemini', NOW)?.email).toBe('plenty');
  });

  it('does not let a low-quota account about to reset jump a qualified one', () => {
    const nearlyEmpty = account('nearly-empty', {
      quota: { state: 'ok', buckets: { gw: bucket(10, 0.1), g5: bucket(10, 0.1) } },
    });
    const enough = account('enough', {
      quota: { state: 'ok', buckets: { gw: bucket(30, 100), g5: bucket(30, 100) } },
    });

    expect(autoPick([nearlyEmpty, enough], GROUP, 'gemini', NOW)?.email).toBe('enough');
  });

  it('reads the urgency from the bottleneck window, not a side window that resets sooner', () => {
    const side = account('side', {
      quota: {
        state: 'ok',
        buckets: { gw: bucket(20, 72), g5: bucket(80, 1), cw: bucket(100, 72), c5: bucket(100, 72) },
      },
    });
    const balanced = account('balanced', {
      quota: {
        state: 'ok',
        buckets: { gw: bucket(30, 24), g5: bucket(30, 24), cw: bucket(30, 24), c5: bucket(30, 24) },
      },
    });

    expect(autoPick([side, balanced], GROUP, 'gemini', NOW)?.email).toBe('balanced');
  });

  it('lets the weekly budget about to reset win over a 5-hour bottleneck with a late weekly reset', () => {
    const fiveHourHeavy = account('five-hour-heavy', {
      quota: { state: 'ok', buckets: { gw: bucket(99, 166.52), g5: bucket(94, 4.41) } },
    });
    const weeklySoon = account('weekly-soon', {
      quota: { state: 'ok', buckets: { gw: bucket(71, 4.98), g5: bucket(86, 4.17) } },
    });

    expect(autoPick([fiveHourHeavy, weeklySoon], GROUP, 'gemini', NOW)?.email).toBe('weekly-soon');
  });

  it('treats a 5-hour bottleneck as urgent when its weekly window resets soon', () => {
    const weeklySoon = account('weekly-soon', {
      quota: { state: 'ok', buckets: { gw: bucket(50, 1), g5: bucket(20, 4) } },
    });
    const balanced = account('balanced', {
      quota: { state: 'ok', buckets: { gw: bucket(80, 24), g5: bucket(80, 24) } },
    });

    expect(autoPick([weeklySoon, balanced], GROUP, 'gemini', NOW)?.email).toBe('weekly-soon');
  });

  it('falls back to the bottleneck reset when the plan lists no weekly window', () => {
    const shortWindow = account('short-window', {
      quota: { state: 'ok', buckets: { g5: bucket(40, 1) } },
    });
    const later = account('later', {
      quota: { state: 'ok', buckets: { g5: bucket(90, 72) } },
    });

    expect(autoPick([later, shortWindow], GROUP, 'gemini', NOW)?.email).toBe('short-window');
  });

  it('treats a missing reset as no urgency', () => {
    const noReset = account('no-reset', { quota: quota({ gw: 50, g5: 50 }, '') });
    const soon = account('soon', {
      quota: { state: 'ok', buckets: { gw: bucket(50, 10), g5: bucket(50, 10) } },
    });

    expect(autoPick([noReset, soon], GROUP, 'gemini', NOW)?.email).toBe('soon');
  });

  it('follows the weekly reset when the weekly and 5-hour windows tie', () => {
    const laterWeekly = account('later-weekly', {
      quota: { state: 'ok', buckets: { gw: bucket(20, 5), g5: bucket(20, 1) } },
    });
    const soonerWeekly = account('sooner-weekly', {
      quota: { state: 'ok', buckets: { gw: bucket(20, 3), g5: bucket(20, 3) } },
    });

    expect(autoPick([laterWeekly, soonerWeekly], GROUP, 'gemini', NOW)?.email).toBe('sooner-weekly');
  });

  it('does not let a tied 5-hour reset shorten the weekly deadline', () => {
    const tied = account('tied', {
      quota: { state: 'ok', buckets: { gw: bucket(20, 100), g5: bucket(20, 0.5) } },
    });
    const weekly = account('weekly', {
      quota: { state: 'ok', buckets: { gw: bucket(50, 10), g5: bucket(100, 1) } },
    });

    expect(autoPick([tied, weekly], GROUP, 'gemini', NOW)?.email).toBe('weekly');
  });

  it('uses the weekly reset when it is the sooner one of a tied bottleneck', () => {
    const weeklySoon = account('weekly-soon', {
      quota: { state: 'ok', buckets: { gw: bucket(20, 0.5), g5: bucket(20, 4) } },
    });
    const balanced = account('balanced', {
      quota: { state: 'ok', buckets: { gw: bucket(30, 1), g5: bucket(30, 1) } },
    });

    expect(autoPick([weeklySoon, balanced], GROUP, 'gemini', NOW)?.email).toBe('weekly-soon');
  });

  it('keeps list order on ties', () => {
    expect(autoPick([account('first'), account('second')], GROUP, 'gemini', NOW)?.email).toBe('first');
  });

  it('only picks from the group asked for, however much the others have left', () => {
    const other = account('other', { rotation_group: 'Free' });
    const ungrouped = account('ungrouped', { rotation_group: null });

    expect(autoPick([other, ungrouped, low, high], GROUP, 'gemini', NOW)?.email).toBe('high');
    expect(autoPick([other, ungrouped, low, high], 'Free', 'gemini', NOW)).toBeNull();
    expect(autoPick([low, high], 'Nobody', 'gemini', NOW)).toBeNull();
  });

  it('needs two accounts in the group, as there is nothing to rotate between otherwise', () => {
    expect(autoPick([high], GROUP, 'gemini', NOW)).toBeNull();
    expect(autoPick([high, account('far', { rotation_group: 'Free' })], GROUP, 'gemini', NOW)).toBeNull();
  });

  it('only considers the accounts that can run the model, once it is known where it runs', () => {
    const gemini4 = account('gemini4', {
      available_models: [{ id: 'gemini-4-neon-high', name: 'Gemini 4 Neon (High)' }],
    });
    const standard = account('standard', {
      quota: quota({ gw: 10, g5: 10, cw: 10, c5: 10 }),
      available_models: [{ id: 'claude-sonnet-4-6', name: 'Claude Sonnet 4.6 (Thinking)' }],
    });

    const pick = (family: Family | null, modelId?: string) =>
      autoPick([gemini4, standard], GROUP, family, NOW, modelId)?.email;

    expect(pick('claude', 'claude-sonnet-4-6')).toBe('standard');
    expect(pick('gemini', 'gemini-4-neon-high')).toBe('gemini4');
    expect(pick('claude')).toBe('gemini4');
    expect(pick(null, 'claude-opus-9')).toBe('gemini4');
  });

  it('counts unknown quota as nothing left, but still a candidate', () => {
    const unknown = account('unknown', { quota: { state: 'unknown' } });
    const spent = account('spent', { quota: quota({ gw: 0, g5: 0, cw: 0, c5: 0 }) });
    expect(autoPick([unknown, spent], GROUP, 'gemini', NOW)?.email).toBe('unknown');
    expect(autoPick([unknown, low], GROUP, 'gemini', NOW)?.email).toBe('low');
  });

  it('judges an account whose plan lists only some windows by the ones it lists', () => {
    const weeklyOnly = account('weekly-only', { quota: quota({ gw: 95 }) });

    expect(autoPick([low, weeklyOnly], GROUP, 'gemini', NOW)?.email).toBe('weekly-only');
    // It lists nothing for Claude, so the other account comes first whatever the list order.
    expect(autoPick([weeklyOnly, low], GROUP, 'claude', NOW)?.email).toBe('low');
  });

  it('never picks an account that is refused', () => {
    const region = account('region', { quota: { state: 'unsupported_region' } });
    const ineligible = account('ineligible', { quota: { state: 'ineligible' } });
    const authFailed = account('auth_failed', { quota: { state: 'auth_failed' } });
    const noLogin = account('no_login', { has_login: false });
    const refused = [region, ineligible, authFailed, noLogin];

    expect(autoPick(refused, GROUP, 'gemini', NOW)).toBeNull();
    expect(autoPick([...refused, low], GROUP, 'gemini', NOW)?.email).toBe('low');
  });
});

describe('bestAccount', () => {
  const low = account('low', { quota: quota({ gw: 90, g5: 10, cw: 90, c5: 90 }) });
  const high = account('high', { quota: quota({ gw: 70, g5: 70, cw: 70, c5: 70 }) });

  it('is the usable account with the most left, whatever group it is in', () => {
    const other = account('other', { rotation_group: null, quota: quota({ gw: 80, g5: 80, cw: 80, c5: 80 }) });

    expect(bestAccount([low, other, high], 'gemini', NOW)?.email).toBe('other');
    expect(bestAccount([], 'gemini', NOW)).toBeNull();
  });

  it('judges whether the model is held over everyone listed, not only the pool', () => {
    const neon = { id: 'gemini-4-neon-high', name: 'Gemini 4 Neon (High)' };
    const holder = account('holder', { available_models: [neon] });
    const unread = account('unread');

    expect(bestAccount([unread], 'gemini', NOW, neon.id, [unread, holder])).toBeNull();
    expect(bestAccount([unread], 'gemini', NOW, neon.id)?.email).toBe('unread');
  });
});
