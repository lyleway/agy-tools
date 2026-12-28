import { describe, expect, it } from 'vitest';
import {
  AUTO_REFRESH_COOLDOWN_MS,
  bucketPct,
  familyKeys,
  familyOf,
  hasDueAccount,
  healthOf,
  needsAutoRefresh,
  orderByQuota,
  remaining,
  selectable,
  sortAccounts,
  staleReason,
  toneOf,
  verifyUrlOf,
  weeklyResetAt,
  WINDOW_LABELS,
} from './quota';
import type { Account, AccountsSnapshot, Quota, QuotaKey } from './types';

const HOUR = 3_600_000;
const NOW = Date.parse('2026-11-18T00:00:00Z');
const LATER = '2026-11-18T05:00:00Z';
const EARLIER = '2026-11-17T20:00:00Z';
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

describe('familyOf', () => {
  it('maps model names to the quota they draw from', () => {
    expect(familyOf('Gemini 3.8 Flash (High)')).toBe('gemini');
    expect(familyOf('claude-opus-4-6-thinking')).toBe('claude');
    expect(familyOf('gpt-oss-120b-medium')).toBe('claude');
    expect(familyOf('')).toBeNull();
  });
});

describe('familyKeys', () => {
  it('lists the 5-hour window before the weekly one, as WINDOW_LABELS does', () => {
    expect(WINDOW_LABELS).toEqual(['5 小时', '每周']);
    expect(familyKeys('gemini')).toEqual(['g5', 'gw']);
    expect(familyKeys('claude')).toEqual(['c5', 'cw']);
  });
});

describe('remaining', () => {
  const sample = quota({ gw: 80, g5: 35, cw: 60, c5: 90 });

  it('is the smallest share across the family windows', () => {
    expect(remaining(sample, 'gemini', NOW)).toBe(35);
    expect(remaining(sample, 'claude', NOW)).toBe(60);
    expect(remaining(sample, null, NOW)).toBe(35);
    expect(remaining(quota({ gw: 80, g5: 90, cw: 20, c5: 70 }), null, NOW)).toBe(20);
  });

  it('treats a window that has reset as full', () => {
    expect(bucketPct({ pct: 3, reset: EARLIER }, NOW)).toBe(100);
    expect(remaining(quota({ gw: 80, g5: 3 }, EARLIER), 'gemini', NOW)).toBe(100);
  });

  it('leaves out a window the report does not list, as a weekly-only plan has no 5-hour one', () => {
    expect(remaining(quota({ gw: 80, g5: -1 }), 'gemini', NOW)).toBe(80);
    expect(remaining(quota({ gw: 80 }), 'gemini', NOW)).toBe(80);
    expect(remaining(quota({ gw: 80 }), null, NOW)).toBe(80);
    expect(remaining(quota({ gw: 0 }), 'gemini', NOW)).toBe(0);
  });

  it('is unknown when the report lists no window of the family', () => {
    expect(remaining(quota({ gw: 80 }), 'claude', NOW)).toBeNull();
    expect(remaining(quota({ gw: -1, g5: -1 }), 'gemini', NOW)).toBeNull();
    expect(remaining({ state: 'ok', buckets: {} }, null, NOW)).toBeNull();
  });

  it('is unknown while the quota is not ok, whatever windows it carries', () => {
    expect(remaining({ state: 'unknown' }, 'gemini', NOW)).toBeNull();
    expect(remaining({ ...quota({ gw: 80, g5: 35 }), state: 'timeout' }, 'gemini', NOW)).toBeNull();
  });
});

describe('toneOf', () => {
  it('splits healthy, running low and low', () => {
    expect([100, 50, 49, 20, 19, 0].map(toneOf)).toEqual([
      'good',
      'good',
      'warn',
      'warn',
      'low',
      'low',
    ]);
    expect(toneOf(null)).toBe('none');
  });
});

describe('healthOf and selectable', () => {
  it('classifies every state', () => {
    const states = (state: Quota['state']) => account('a', { quota: { state } });
    expect(healthOf(account('a'))).toBe('ok');
    expect(healthOf(states('unknown'))).toBe('pending');
    expect(healthOf(states('no_keychain'))).toBe('login');
    expect(healthOf(states('auth_failed'))).toBe('login');
    expect(healthOf(states('unsupported_region'))).toBe('region');
    expect(healthOf(states('ineligible'))).toBe('unavailable');
    expect(healthOf(states('timeout'))).toBe('unreachable');
    expect(healthOf(account('a', { has_login: false }))).toBe('login');
  });

  it('only blocks accounts that cannot sign in or that Google refuses', () => {
    expect(selectable(account('a'))).toBe(true);
    expect(selectable(account('a', { quota: { state: 'timeout' } }))).toBe(true);
    expect(selectable(account('a', { quota: { state: 'unknown' } }))).toBe(true);
    expect(selectable(account('a', { has_login: false }))).toBe(false);
    expect(selectable(account('a', { quota: { state: 'unsupported_region' } }))).toBe(false);
    expect(selectable(account('a', { quota: { state: 'ineligible' } }))).toBe(false);
  });
});

describe('verifyUrlOf', () => {
  const link = 'https://accounts.google.com/v3/signin/continue?plt=abc';

  it('gives the link only while Google refuses the account until it is verified', () => {
    expect(verifyUrlOf(account('a', { quota: { state: 'ineligible', verify_url: link } }))).toBe(link);
    expect(verifyUrlOf(account('a', { quota: { state: 'ineligible' } }))).toBeUndefined();
  });

  it('ignores a link left on an account that is usable again', () => {
    expect(verifyUrlOf(account('a', { quota: { state: 'ok', verify_url: link } }))).toBeUndefined();
  });
});

describe('orderByQuota', () => {
  const emails = (accounts: readonly Account[]) => accounts.map((item) => item.email);
  const geminiSpent = (email: string) =>
    account(email, { quota: quota({ gw: 0, g5: 100, cw: 100, c5: 100 }) });
  const allSpent = (email: string) =>
    account(email, { quota: quota({ gw: 0, g5: 0, cw: 0, c5: 0 }) });

  it('puts the accounts with quota first, keeping the order within each group', () => {
    const list = [
      allSpent('spent1'),
      geminiSpent('half1'),
      account('full1'),
      account('full2'),
      geminiSpent('half2'),
      allSpent('spent2'),
    ];

    expect(emails(orderByQuota(list, null, NOW))).toEqual([
      'full1',
      'full2',
      'half1',
      'half2',
      'spent1',
      'spent2',
    ]);
  });

  it('ranks by the family asked about', () => {
    const list = [geminiSpent('half'), account('full')];

    expect(emails(orderByQuota(list, 'gemini', NOW))).toEqual(['full', 'half']);
    expect(emails(orderByQuota(list, 'claude', NOW))).toEqual(['half', 'full']);
  });

  it('reads only the windows that can be read', () => {
    const weekly = (email: string, gw: number, cw: number) =>
      account(email, { quota: quota({ gw, g5: -1, cw, c5: -1 }) });
    const unread = account('unread', { quota: { state: 'ok', buckets: {} } });

    expect(
      emails(orderByQuota([unread, weekly('spent-gemini', 0, 50), weekly('both', 30, 50)], null, NOW)),
    ).toEqual(['both', 'spent-gemini', 'unread']);
  });

  it('counts a window that has reset as full', () => {
    const spentAt = (email: string, reset: string) =>
      account(email, { quota: quota({ gw: 0, g5: 0, cw: 0, c5: 0 }, reset) });

    expect(
      emails(orderByQuota([spentAt('waiting', LATER), spentAt('reset', EARLIER)], null, NOW)),
    ).toEqual(['reset', 'waiting']);
  });

  it('puts refused accounts and accounts never read last, whatever their old numbers say', () => {
    const full = quota({ gw: 100, g5: 100, cw: 100, c5: 100 });
    const refused = account('refused', { quota: { ...full, state: 'auth_failed' } });
    const signedOut = account('signed-out', { has_login: false });
    const pending = account('pending', { quota: { state: 'unknown' } });
    const unreachable = account('unreachable', { quota: { ...full, state: 'timeout' } });

    expect(
      emails(orderByQuota([refused, signedOut, pending, unreachable, account('ok')], null, NOW)),
    ).toEqual(['unreachable', 'ok', 'refused', 'signed-out', 'pending']);
  });

  it('keeps equal accounts in their order however many there are', () => {
    const many = Array.from({ length: 40 }, (_, index) =>
      index % 2 === 0 ? allSpent(`spent${String(index)}`) : account(`full${String(index)}`),
    );
    const all = emails(many);

    expect(emails(orderByQuota(many, null, NOW))).toEqual([
      ...all.filter((email) => email.startsWith('full')),
      ...all.filter((email) => email.startsWith('spent')),
    ]);
  });

  it('leaves the list it is given alone', () => {
    const list = [allSpent('spent'), account('full')];

    orderByQuota(list, null, NOW);

    expect(emails(list)).toEqual(['spent', 'full']);
  });
});

describe('sortAccounts', () => {
  const emails = (accounts: readonly Account[]) => accounts.map((item) => item.email);
  const at = (hours: number) => new Date(NOW + hours * HOUR).toISOString();
  const bucket = (pct: number, reset: string) => ({ pct, reset });
  const weeklyAccount = (email: string, gw: string, cw = gw) =>
    account(email, {
      quota: {
        state: 'ok',
        buckets: { gw: bucket(80, gw), g5: bucket(80, at(1)), cw: bucket(80, cw), c5: bucket(80, at(1)) },
      },
    });

  it('reads the next weekly reset of the chosen family, or the earliest of both', () => {
    const both = weeklyAccount('both', at(48), at(6));

    expect(weeklyResetAt(both, 'gemini', NOW)).toBe(NOW + 48 * HOUR);
    expect(weeklyResetAt(both, 'claude', NOW)).toBe(NOW + 6 * HOUR);
    expect(weeklyResetAt(both, null, NOW)).toBe(NOW + 6 * HOUR);
  });

  it('has no weekly deadline for a missing, unlisted, unreadable, past or unread window', () => {
    const missing = account('missing', {
      quota: { state: 'ok', buckets: { g5: bucket(80, at(2)) } },
    });
    const unlisted = account('unlisted', {
      quota: { state: 'ok', buckets: { gw: bucket(-1, at(2)) } },
    });
    const unreadable = account('unreadable', {
      quota: { state: 'ok', buckets: { gw: bucket(80, 'soon') } },
    });
    const past = account('past', {
      quota: { state: 'ok', buckets: { gw: bucket(80, EARLIER) } },
    });
    const unknown = account('unknown', { quota: { state: 'unknown' } });

    for (const item of [missing, unlisted, unreadable, past, unknown]) {
      expect(weeklyResetAt(item, null, NOW)).toBeNull();
    }
  });

  it('puts the account whose weekly window resets soonest first, using the requested family', () => {
    const list = [
      weeklyAccount('later', at(48), at(48)),
      weeklyAccount('soon-claude', at(100), at(2)),
      weeklyAccount('soon-gemini', at(1), at(100)),
    ];

    expect(emails(sortAccounts(list, null, NOW, 'weekly'))).toEqual([
      'soon-gemini',
      'soon-claude',
      'later',
    ]);
    expect(emails(sortAccounts(list, 'gemini', NOW, 'weekly'))).toEqual([
      'soon-gemini',
      'later',
      'soon-claude',
    ]);
  });

  it('puts accounts without a future weekly reset last, keeps ties and leaves the input alone', () => {
    const list = [
      account('unknown', { quota: { state: 'unknown' } }),
      weeklyAccount('later', at(48)),
      weeklyAccount('past', EARLIER),
      weeklyAccount('tied-1', at(6)),
      weeklyAccount('tied-2', at(6)),
      account('missing', { quota: { state: 'ok', buckets: {} } }),
    ];

    expect(emails(sortAccounts(list, null, NOW, 'weekly'))).toEqual([
      'tied-1',
      'tied-2',
      'later',
      'unknown',
      'past',
      'missing',
    ]);
    expect(emails(list)).toEqual([
      'unknown',
      'later',
      'past',
      'tied-1',
      'tied-2',
      'missing',
    ]);
  });

  it('keeps the quota-first display order unless weekly sorting is chosen', () => {
    const list = [
      account('spent', { quota: quota({ gw: 0, g5: 0, cw: 0, c5: 0 }) }),
      account('full'),
    ];

    expect(emails(sortAccounts(list, null, NOW))).toEqual(
      emails(orderByQuota(list, null, NOW)),
    );
  });
});

describe('needsAutoRefresh', () => {
  const snapshotOf = (...accounts: Account[]): AccountsSnapshot => ({
    slot_email: accounts[0]?.email ?? null,
    accounts,
  });

  it('skips when snapshot has no accounts or cooldown has not elapsed', () => {
    const staleSec = (NOW - 40 * 60_000) / 1000;
    const stale = account('a', { quota: { state: 'ok', checked_at: staleSec } });
    const recentCheckedSec = (NOW - 2 * 60_000) / 1000;
    const recent = account('b', { quota: { state: 'ok', checked_at: recentCheckedSec } });

    expect(needsAutoRefresh(snapshotOf(), 0, NOW)).toBe(false);
    expect(needsAutoRefresh(snapshotOf(stale), NOW - 4 * 60_000, NOW)).toBe(false);
    expect(needsAutoRefresh(snapshotOf(stale, recent), 0, NOW)).toBe(false);
    expect(needsAutoRefresh(snapshotOf(stale), NOW - AUTO_REFRESH_COOLDOWN_MS, NOW)).toBe(true);
  });

  it('skips when all accounts are still within backend cache or refusal TTL', () => {
    const okFresh = account('ok', { quota: { state: 'ok', checked_at: (NOW - 29 * 60_000) / 1000 } });
    const noKeyFresh = account('nokey', {
      quota: { state: 'no_keychain', checked_at: (NOW - 29 * 60_000) / 1000 },
    });
    const refusedFresh = account('refused', {
      quota: { state: 'ineligible', checked_at: (NOW - 23 * 3600_000) / 1000 },
    });

    expect(needsAutoRefresh(snapshotOf(okFresh, noKeyFresh, refusedFresh), 0, NOW)).toBe(false);
  });

  it('asks a refused location again like a report, but not an account Google refuses', () => {
    const checkedAt = (NOW - 31 * 60_000) / 1000;
    const region = account('region', { quota: { state: 'unsupported_region', checked_at: checkedAt } });
    const ineligible = account('ineligible', { quota: { state: 'ineligible', checked_at: checkedAt } });

    expect(hasDueAccount(snapshotOf(region), NOW)).toBe(true);
    expect(hasDueAccount(snapshotOf(ineligible), NOW)).toBe(false);
  });

  it('triggers when any account is unknown, stale, or past retry backoff', () => {
    const unknown = account('unknown', { quota: { state: 'unknown' } });
    const staleFailure = account('stale', {
      quota: {
        state: 'ok',
        checked_at: (NOW - 6 * 60_000) / 1000,
        failure: 'timeout',
        failures: 3,
      },
    });
    const backoffPending = account('wait', {
      quota: {
        state: 'ok',
        checked_at: (NOW - 5 * 60_000) / 1000,
        failure: 'auth_failed',
        failures: 5,
      },
    });
    const futureClock = account('future', {
      quota: { state: 'ok', checked_at: (NOW + 60_000) / 1000 },
    });

    expect(hasDueAccount(snapshotOf(backoffPending), NOW)).toBe(false);
    expect(needsAutoRefresh(snapshotOf(backoffPending), 0, NOW)).toBe(false);
    expect(needsAutoRefresh(snapshotOf(unknown), 0, NOW)).toBe(true);
    expect(needsAutoRefresh(snapshotOf(staleFailure), 0, NOW)).toBe(true);
    expect(needsAutoRefresh(snapshotOf(futureClock), 0, NOW)).toBe(true);
  });

  it('checks an account flagged for a recheck even though its backoff has not run out', () => {
    const backoffPending = account('wait', {
      quota: {
        state: 'ok',
        checked_at: (NOW - 5 * 60_000) / 1000,
        failure: 'auth_failed',
        failures: 5,
      },
    });
    const flagged = { ...backoffPending, quota: { ...backoffPending.quota, recheck: true } };

    expect(hasDueAccount(snapshotOf(backoffPending), NOW)).toBe(false);
    expect(hasDueAccount(snapshotOf(flagged), NOW)).toBe(true);
  });
});

describe('staleReason', () => {
  const stale = (failure: Quota['failure'], failures = 1): Quota => ({
    ...quota({ gw: 50, g5: 50 }),
    failure,
    failures,
  });

  it('says nothing while the numbers are current', () => {
    expect(staleReason(quota({ gw: 50, g5: 50 }))).toBeNull();
  });

  it('blames the connection only for a timeout', () => {
    expect(staleReason(stale('timeout'))?.badge).toBe('连接超时');
    expect(staleReason(stale('error'))).toMatchObject({ badge: '查询出错', suggestRelogin: false });
  });

  it('asks for signing in again only once the login check has failed repeatedly', () => {
    expect(staleReason(stale('auth_failed', 1))).toMatchObject({
      badge: '登录待验证',
      suggestRelogin: false,
    });
    expect(staleReason(stale('auth_failed', 2))).toMatchObject({
      badge: '需重新登录',
      suggestRelogin: true,
    });
  });
});
