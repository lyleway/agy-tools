import { describe, expect, it } from 'vitest';
import { quotaOf, GEMINI_4_LIST, STANDARD_LIST } from '../bridge/mock-data';
import type { Account, AccountsSnapshot, Quota, WarmupState } from './types';
import {
  WARMUP_DETAILS,
  WARMUP_LABELS,
  WARMUP_TONES,
  warmupNeedsRefresh,
  warmupStateOf,
  warmupTitle,
} from './warmup';

const NOW = Date.parse('2026-11-18T12:00:00Z');
const FUTURE = '2026-11-20T12:00:00Z';
const PAST = '2026-11-17T12:00:00Z';

function account(overrides: Partial<Account> = {}): Account {
  return {
    email: 'alice@gmail.com',
    auth_method: 'consumer',
    has_login: true,
    rotation_group: 'Pro',
    weight: 50,
    alias: '',
    quota: quotaOf({ gw: 80, g5: 80, cw: 80, c5: 80 }),
    available_models: GEMINI_4_LIST,
    ...overrides,
  };
}

function unusedQuota(gemini = true, claude = true): Quota {
  const quota = quotaOf({ gw: 80, g5: 80, cw: 80, c5: 80 });
  return {
    ...quota,
    buckets: {
      ...quota.buckets,
      ...(gemini ? { gw: { pct: 100, reset: '' } } : {}),
      ...(claude ? { cw: { pct: 100, reset: '' } } : {}),
    },
  };
}

const snapshotOf = (...accounts: Account[]): AccountsSnapshot => ({
  slot_email: null,
  accounts,
});

describe('warmup labels', () => {
  it('maps every status to its Chinese word, tone and detail', () => {
    expect(WARMUP_LABELS).toEqual({
      pending: '待预热',
      warming: '预热中',
      warmed: '已自动预热',
    });
    expect(WARMUP_TONES).toEqual({ pending: 'warn', warming: 'info', warmed: 'good' });
    expect(Object.keys(WARMUP_DETAILS)).toEqual(['pending', 'warming', 'warmed']);
  });
});

describe('warmupStateOf', () => {
  it('returns the core status directly and leaves an ordinary account without one', () => {
    const pending: WarmupState = { status: 'pending' };
    expect(warmupStateOf(account({ warmup: { gemini: pending } }), 'gemini', NOW)).toEqual(pending);
    expect(warmupStateOf(account({ warmup: { gemini: { status: 'warming' } } }), 'gemini', NOW)).toEqual({
      status: 'warming',
    });
    expect(warmupStateOf(account({ warmup: { claude: { status: 'warmed' } } }), 'claude', NOW)).toEqual({
      status: 'warmed',
    });
    expect(warmupStateOf(account(), 'gemini', NOW)).toBeNull();
  });

  it('turns an unused weekly cycle with an offered family model into pending', () => {
    const unused = account({ quota: unusedQuota(), warmup: {} });
    expect(warmupStateOf(unused, 'gemini', NOW)).toEqual({ status: 'pending' });
    expect(warmupStateOf(account({ quota: unusedQuota(), available_models: [] }), 'gemini', NOW)).toBeNull();
    expect(warmupStateOf(account({ quota: unusedQuota(), available_models: STANDARD_LIST }), 'gemini', NOW)).toEqual({
      status: 'pending',
    });
    expect(warmupStateOf(account({ quota: unusedQuota(), available_models: undefined }), 'gemini', NOW)).toBeNull();
  });

  it('shows warmed only while its weekly reset is still ahead, then a new cycle is pending', () => {
    const quota = quotaOf({ gw: 80, g5: 80, cw: 80, c5: 80 });
    const warmed = account({ quota, warmup: { claude: { status: 'warmed' } } });
    expect(warmupStateOf(warmed, 'claude', NOW)).toEqual({ status: 'warmed' });
    const expired = account({
      quota: {
        ...quota,
        buckets: { ...quota.buckets, cw: { pct: 80, reset: PAST } },
      },
      warmup: { claude: { status: 'warmed' } },
    });
    expect(warmupStateOf(expired, 'claude', NOW)).toEqual({ status: 'pending' });
    const expiredWithoutModels = account({
      quota: {
        ...quota,
        buckets: { ...quota.buckets, cw: { pct: 80, reset: PAST } },
      },
      available_models: undefined,
      warmup: { claude: { status: 'warmed' } },
    });
    expect(warmupStateOf(expiredWithoutModels, 'claude', NOW)).toBeNull();
  });

  it('never reports a status for a quota that was not read ok', () => {
    expect(
      warmupStateOf(
        account({ quota: { state: 'timeout' }, warmup: { gemini: { status: 'pending' } } }),
        'gemini',
        NOW,
      ),
    ).toBeNull();
    expect(warmupStateOf(account({ quota: { state: 'timeout' } }), 'gemini', NOW)).toBeNull();
  });

  it('explains a cooling-down pending family in its hover text', () => {
    const nowSeconds = NOW / 1000;
    expect(warmupTitle({ status: 'pending' }, NOW)).toBe(WARMUP_DETAILS.pending);
    expect(warmupTitle({ status: 'pending', retry_at: nowSeconds + 60 }, NOW)).toContain('冷却结束后会自动重试');
    expect(warmupTitle({ status: 'pending', retry_at: nowSeconds - 1 }, NOW)).toBe(WARMUP_DETAILS.pending);
  });
});

describe('warmupNeedsRefresh', () => {
  it('asks for a refresh immediately when a pending family is ready', () => {
    const pending = account({ warmup: { gemini: { status: 'pending' } } });
    expect(warmupNeedsRefresh(snapshotOf(pending), NOW)).toBe(true);
    expect(warmupNeedsRefresh(snapshotOf(account()), NOW)).toBe(false);
    expect(warmupNeedsRefresh(null, NOW)).toBe(false);
  });

  it('waits for the cooldown of a failed warmup and never triggers while warming', () => {
    const nowSeconds = NOW / 1000;
    const cooling = account({ warmup: { gemini: { status: 'pending', retry_at: nowSeconds + 30 } } });
    expect(warmupNeedsRefresh(snapshotOf(cooling), NOW)).toBe(false);
    expect(warmupNeedsRefresh(snapshotOf(cooling), (nowSeconds + 30) * 1000)).toBe(true);
    const warming = account({
      quota: unusedQuota(true, false),
      warmup: { gemini: { status: 'warming' } },
    });
    expect(warmupNeedsRefresh(snapshotOf(warming), NOW)).toBe(false);
  });

  it('detects an unused weekly window or a weekly reset that has just passed', () => {
    expect(warmupNeedsRefresh(snapshotOf(account({ quota: unusedQuota() })), NOW)).toBe(true);
    const expired = account({ quota: quotaOf({ gw: 80, g5: 80, cw: 80, c5: 80 }) });
    expired.quota.buckets = { ...expired.quota.buckets, gw: { pct: 40, reset: PAST } };
    expect(warmupNeedsRefresh(snapshotOf(expired), NOW)).toBe(true);
    expect(warmupNeedsRefresh(snapshotOf(account()), NOW)).toBe(false);
    expect(warmupNeedsRefresh(snapshotOf(account({ available_models: undefined, quota: unusedQuota() })), NOW)).toBe(false);
    expect(warmupNeedsRefresh(snapshotOf(account({ quota: { state: 'timeout' } })), NOW)).toBe(false);
  });

  it('ignores a warmed window and a family whose model list does not offer the family', () => {
    const warmed = account({
      quota: quotaOf({ gw: 80, g5: 80, cw: 80, c5: 80 }),
      warmup: { claude: { status: 'warmed' } },
    });
    expect(warmupNeedsRefresh(snapshotOf(warmed), NOW)).toBe(false);
    const geminiOnly = STANDARD_LIST.filter((model) => model.id.includes('gemini'));
    expect(
      warmupNeedsRefresh(snapshotOf(account({ quota: unusedQuota(), available_models: geminiOnly })), NOW),
    ).toBe(true);
    const noModel = account({ quota: unusedQuota(true, false), available_models: [] });
    expect(warmupNeedsRefresh(snapshotOf(noModel), NOW)).toBe(false);
  });

  it('keeps a future weekly reset quiet', () => {
    const quota = quotaOf({ gw: 80, g5: 80, cw: 80, c5: 80 });
    quota.buckets = { ...quota.buckets, gw: { pct: 100, reset: FUTURE } };
    expect(warmupNeedsRefresh(snapshotOf(account({ quota })), NOW)).toBe(false);
  });
});
