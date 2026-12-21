import { describe, expect, it } from 'vitest';
import { autoPick, bestAccount } from './quota';
import type { Account, Family, Quota, QuotaKey } from './types';

const NOW = Date.parse('2026-11-18T00:00:00Z');
const LATER = '2026-11-18T05:00:00Z';
const GROUP = 'Pro';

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
