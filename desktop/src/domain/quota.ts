/**
 * Reading an account's quota: what is left, how healthy the account is, and a UI preview of
 * which one an automatic session in a rotation group would start on.
 *
 * [INPUT]
 * - domain/catalog::capable (POS: 账号模型清单判定)
 * - domain/format::resetPassed (POS: 文案格式化)
 * - domain/rotation::membersOf (POS: 轮换分组)
 * - domain/types::Account, AccountsSnapshot, Bucket, Family, Quota, QuotaKey (POS: 领域类型)
 * [OUTPUT]
 * - familyOf / familyKeys / remaining / bucketPct / toneOf / unlistedWindowNote: 额度读取与无数据窗口的说明
 * - healthOf / selectable / isSpent / bestAccount / autoPick / orderByQuota / sortAccounts /
 *   weeklyResetAt / staleReason / verifyUrlOf:
 *   健康度、额度是否全部用尽、按权重与周额度重置紧迫度估算起始账号（界面预览，实际启动由核心
 *   ranking 决定）、有额度优先或按周限重置时间排序、失败说明与账号验证链接
 * - AccountSort: 账号列表排序方式
 * - Tone / AccountHealth / StaleReason / HEALTH_TEXT: 额度档位、账号健康度、旧额度的失败说明与各健康度的说明文案
 * - AUTO_REFRESH_COOLDOWN_MS / hasDueAccount / needsAutoRefresh: 自动刷新冷却与缓存到期判定
 * - FAMILIES / FAMILY_LABEL / FAMILY_SHORT_LABEL / WINDOW_LABELS / LOW_PCT / HEALTHY_PCT: 文案与阈值
 * [POS] 额度读取与自动选号。读取账号还剩多少额度与健康度，在界面里估算自动轮换会话的起始账号
 *       （只在所选分组里选，只考虑能运行所选模型的账号；实际启动/切换以核心 ranking 为准），
 *       并把账号按还有额度优先或周限重置时间从近到远排好（只用于显示，不参与选号）。
 */

import { capable } from './catalog';
import { parseReset, resetPassed } from './format';
import { membersOf } from './rotation';
import type { Account, AccountsSnapshot, Bucket, Family, Quota, QuotaKey } from './types';

/** A family's quota windows, the 5-hour one first and the weekly one second (see WINDOW_LABELS). */
const FAMILY_KEYS: Record<Family, readonly [QuotaKey, QuotaKey]> = {
  gemini: ['g5', 'gw'],
  claude: ['c5', 'cw'],
};
const ALL_KEYS: readonly QuotaKey[] = ['g5', 'gw', 'c5', 'cw'];

/** Quota families in display order. */
export const FAMILIES: readonly Family[] = ['gemini', 'claude'];
export const FAMILY_LABEL: Record<Family, string> = { gemini: 'Gemini', claude: 'Claude · GPT' };
/** For narrow columns; the family's models are listed where space allows. */
export const FAMILY_SHORT_LABEL: Record<Family, string> = { gemini: 'Gemini', claude: 'Claude' };
export const WINDOW_LABELS = ['5 小时', '每周'] as const;

/** Same thresholds the terminal tools use to call an account healthy, running low, or low. */
export const LOW_PCT = 20;
export const HEALTHY_PCT = 50;

export type Tone = 'good' | 'warn' | 'low' | 'none';

export function familyOf(model: string): Family | null {
  const name = model.toLowerCase();
  if (name.includes('gemini')) return 'gemini';
  if (name.includes('claude') || name.includes('gpt')) return 'claude';
  return null;
}

export function familyKeys(family: Family): readonly [QuotaKey, QuotaKey] {
  return FAMILY_KEYS[family];
}

/** A window that has reset since it was measured is full again. */
export function bucketPct(bucket: Bucket | undefined, now: number): number | null {
  if (bucket === undefined || bucket.pct < 0) return null;
  return resetPassed(bucket.reset, now) ? 100 : bucket.pct;
}

/** The shares left in those of `keys` that the report lists; a window it leaves out is not one. */
function listedShares(quota: Quota, keys: readonly QuotaKey[], now: number): number[] {
  return keys
    .map((key) => bucketPct(quota.buckets?.[key], now))
    .filter((share): share is number => share !== null);
}

/**
 * The smallest share left across the family's windows that the report lists (every window when
 * no family is given); null when it lists none. A plan may lack a window of some kind (a
 * weekly-only one has no 5-hour window), which then says nothing either way.
 */
export function remaining(quota: Quota, family: Family | null, now: number): number | null {
  if (quota.state !== 'ok') return null;
  const shares = listedShares(quota, family ? FAMILY_KEYS[family] : ALL_KEYS, now);
  return shares.length > 0 ? Math.min(...shares) : null;
}

/**
 * The hover note for a window that shows no figure. A quota that was read leaves the window out of
 * its report; one that was not read says nothing about any window, so it gets no note.
 */
export function unlistedWindowNote(quota: Quota, key: QuotaKey, now: number): string | undefined {
  if (quota.state !== 'ok' || bucketPct(quota.buckets?.[key], now) !== null) return undefined;
  return '官方没有给出这项额度';
}

export function toneOf(pct: number | null): Tone {
  if (pct === null) return 'none';
  if (pct >= HEALTHY_PCT) return 'good';
  return pct >= LOW_PCT ? 'warn' : 'low';
}

export type AccountHealth = 'ok' | 'pending' | 'login' | 'region' | 'unavailable' | 'unreachable';

export function healthOf(account: Account): AccountHealth {
  if (!account.has_login) return 'login';
  switch (account.quota.state) {
    case 'ok':
      return 'ok';
    case 'unknown':
      return 'pending';
    case 'no_keychain':
    case 'auth_failed':
      return 'login';
    case 'unsupported_region':
      return 'region';
    case 'ineligible':
      return 'unavailable';
    case 'parse_err':
    case 'timeout':
    case 'error':
      return 'unreachable';
  }
}

export const HEALTH_TEXT: Record<Exclude<AccountHealth, 'ok'>, string> = {
  pending: '正在获取额度',
  login: '需要重新登录',
  region: '地区受限',
  unavailable: '暂无使用资格',
  unreachable: '暂时无法获取额度',
};

/** Google's account-verification link; offered only while the account is refused until verified. */
export function verifyUrlOf(account: Account): string | undefined {
  return healthOf(account) === 'unavailable' ? account.quota.verify_url : undefined;
}

/** Health values that rule an account out: a session pinned to it would be refused. */
const REFUSED: readonly AccountHealth[] = ['login', 'region', 'unavailable'];

/** Whether a session can be pinned to the account right now. */
export function selectable(account: Account): boolean {
  return !REFUSED.includes(healthOf(account));
}

/** What the domain preview compares between accounts: weight, qualified quota, urgency, quota. */
interface PickRank {
  weight: number;
  qualified: boolean;
  urgency: number;
  pct: number;
}

/** When the weekly window of `key`'s family resets ahead, or null without a known deadline. */
function weeklyDeadlineOf(key: QuotaKey, quota: Quota, now: number): number | null {
  const weeklyKey: QuotaKey = key === 'gw' || key === 'g5' ? 'gw' : 'cw';
  const weekly = quota.buckets?.[weeklyKey];
  const bucket = weekly !== undefined && weekly.pct >= 0 ? weekly : quota.buckets?.[key];
  if (bucket === undefined) return null;
  const at = parseReset(bucket.reset);
  return at !== null && at > now ? at : null;
}

/**
 * Bottleneck quota per hour until the weekly budget holding it resets; 0 without a deadline.
 * A 5-hour reset only restores the rate at which the weekly budget can be spent.
 */
function urgencyOf(quota: Quota, family: Family | null, now: number): number {
  if (quota.state !== 'ok') return 0;
  const shares: { key: QuotaKey; pct: number }[] = [];
  for (const key of family ? FAMILY_KEYS[family] : ALL_KEYS) {
    const pct = bucketPct(quota.buckets?.[key], now);
    if (pct !== null) shares.push({ key, pct });
  }
  if (shares.length === 0) return 0;
  const bottleneck = Math.min(...shares.map((share) => share.pct));
  if (bottleneck <= 0) return 0;
  const hours: number[] = [];
  for (const share of shares) {
    if (share.pct !== bottleneck) continue;
    const deadline = weeklyDeadlineOf(share.key, quota, now);
    if (deadline === null) return 0;
    hours.push((deadline - now) / 3_600_000);
  }
  if (hours.length === 0) return 0;
  return bottleneck / Math.min(...hours);
}

function rankOf(account: Account, family: Family | null, now: number): PickRank {
  const pct = remaining(account.quota, family, now) ?? 0;
  return {
    weight: account.weight,
    qualified: pct >= LOW_PCT,
    urgency: urgencyOf(account.quota, family, now),
    pct,
  };
}

/** Whether `candidate` beats `current` by weight, enough quota, expiry urgency, then quota. */
function better(candidate: PickRank, current: PickRank): boolean {
  if (candidate.weight !== current.weight) return candidate.weight > current.weight;
  if (candidate.qualified !== current.qualified) return candidate.qualified;
  if (candidate.urgency !== current.urgency) return candidate.urgency > current.urgency;
  return candidate.pct > current.pct;
}

/**
 * The account of `pool` the domain preview prefers among those that can run `modelId`
 * (see `capable`; `everyone` is every listed account) and can be used; null when there is none.
 * The heavier account comes first, then one with enough quota (`LOW_PCT`), then the bottleneck
 * quota per hour until its family's weekly window resets, then more quota left; ties keep list
 * order. The core's actual start/handoff ranking (`ranking.py`) adds the six-hour earliest-reset
 * priority and cross-family failover.
 */
export function bestAccount(
  pool: readonly Account[],
  family: Family | null,
  now: number,
  modelId = '',
  everyone: readonly Account[] = pool,
): Account | null {
  let best: Account | null = null;
  let bestRank: PickRank | null = null;
  for (const account of capable(pool, modelId, everyone).filter(selectable)) {
    const rank = rankOf(account, family, now);
    if (bestRank === null || better(rank, bestRank)) {
      best = account;
      bestRank = rank;
    }
  }
  return best;
}

/**
 * The account the New Session preview shows the automatic group starting on: its best member
 * (see `bestAccount`). Null when the group has fewer than two accounts, as there is nothing to
 * rotate between. The core's `launch.choose_account` makes the actual start decision.
 */
export function autoPick(
  accounts: readonly Account[],
  group: string,
  family: Family | null,
  now: number,
  modelId = '',
): Account | null {
  const members = membersOf(accounts, group);
  return members.length < 2 ? null : bestAccount(members, family, now, modelId, accounts);
}

/**
 * Whether the family can still run: a window of it has been read and none of those read is spent.
 * A window that cannot be read says nothing either way (a free account has no 5-hour one).
 */
function familyHasQuota(quota: Quota, family: Family, now: number): boolean {
  const shares = listedShares(quota, familyKeys(family), now);
  return shares.length > 0 && !shares.includes(0);
}

/**
 * Whether the account has used up every family: a window of each has been read and is empty.
 * A family nothing is known about never counts, so this only holds when the answer is certain.
 */
export function isSpent(account: Account, now: number): boolean {
  return (
    healthOf(account) === 'ok' &&
    FAMILIES.every((family) => listedShares(account.quota, familyKeys(family), now).includes(0))
  );
}

/**
 * The accounts with quota left first: the more of `family` (both when null) an account can still
 * run, the earlier it comes; equal ones keep their order. A refused account runs nothing.
 * Only whether a family is spent counts, never how much is left, so the order moves when an
 * account runs out or a window resets, not on every refresh.
 */
export function orderByQuota(
  accounts: readonly Account[],
  family: Family | null,
  now: number,
): Account[] {
  const scope: readonly Family[] = family === null ? FAMILIES : [family];
  const familiesLeft = (account: Account) =>
    selectable(account)
      ? scope.filter((each) => familyHasQuota(account.quota, each, now)).length
      : 0;
  return accounts
    .map((account) => ({ account, left: familiesLeft(account) }))
    .sort((a, b) => b.left - a.left)
    .map(({ account }) => account);
}

/** How account lists are ordered: the default quota-first display order, or by weekly reset time. */
export type AccountSort = 'quota' | 'weekly';

/** The weekly window of each family; the long-term budget that refreshes at its reset. */
const WEEKLY_KEY: Record<Family, QuotaKey> = { gemini: 'gw', claude: 'cw' };

/**
 * The next weekly reset of an account's scope (both families when none is given), in epoch ms;
 * null when no weekly window in the scope has a reset ahead (missing, unreadable or already past).
 */
export function weeklyResetAt(account: Account, family: Family | null, now: number): number | null {
  if (account.quota.state !== 'ok') return null;
  const keys: readonly QuotaKey[] = family ? [WEEKLY_KEY[family]] : [WEEKLY_KEY.gemini, WEEKLY_KEY.claude];
  let earliest: number | null = null;
  for (const key of keys) {
    const bucket = account.quota.buckets?.[key];
    if (bucket === undefined || bucket.pct < 0) continue;
    const at = parseReset(bucket.reset);
    if (at === null || at <= now) continue;
    if (earliest === null || at < earliest) earliest = at;
  }
  return earliest;
}

/**
 * Accounts in the chosen display order, always leaving the given list alone. `quota` keeps
 * accounts with quota left first (see `orderByQuota`); `weekly` puts the account whose weekly
 * window resets soonest first, accounts without a future weekly reset last and ties in list
 * order, all judged by the clock at `now`.
 */
export function sortAccounts(
  accounts: readonly Account[],
  family: Family | null,
  now: number,
  sort: AccountSort = 'quota',
): Account[] {
  if (sort !== 'weekly') return orderByQuota(accounts, family, now);
  return accounts
    .map((account, index) => ({ account, index, at: weeklyResetAt(account, family, now) }))
    .sort((a, b) => {
      if (a.at === null || b.at === null) {
        if (a.at !== b.at) return a.at === null ? 1 : -1;
        return a.index - b.index;
      }
      return a.at === b.at ? a.index - b.index : a.at - b.at;
    })
    .map(({ account }) => account);
}

export interface StaleReason {
  badge: string;
  detail: string;
  suggestRelogin: boolean;
}

/** Explains why cached quota numbers are old and whether re-login is recommended. */
export function staleReason(quota: Quota): StaleReason | null {
  if (quota.state !== 'ok' || quota.failure === undefined) return null;
  if (quota.failure === 'auth_failed') {
    if ((quota.failures ?? 0) >= 2) {
      return {
        badge: '需重新登录',
        detail: '登录校验反复失败，请重新登录（当前显示为上次缓存数据）。',
        suggestRelogin: true,
      };
    }
    return {
      badge: '登录待验证',
      detail: '最近一次登录校验未通过，可点击刷新重试或重新登录（当前显示为上次缓存数据）。',
      suggestRelogin: false,
    };
  }
  if (quota.failure === 'timeout') {
    return {
      badge: '连接超时',
      detail: '代理或网络连接超时，可点击刷新重试（当前显示为上次缓存数据）。',
      suggestRelogin: false,
    };
  }
  if (quota.failure === 'error') {
    return {
      badge: '查询出错',
      detail:
        '最近一次查询出错，稍后会自动重试；一直没有恢复时，可点击刷新，或重新登录该账号（当前显示为上次缓存数据）。',
      suggestRelogin: false,
    };
  }
  return {
    badge: '数据较旧',
    detail: '最近一次更新没有成功，显示的是之前的数据。',
    suggestRelogin: false,
  };
}

/** Shared cross-window cooldown before automatic checks trigger another quota refresh. */
export const AUTO_REFRESH_COOLDOWN_MS = 5 * 60_000;
// The lifetimes the core gives an answer (usage_cache.py). Only a refusal of the account itself
// stands for a day; a refused location follows the network, so it is asked again like a report.
const CACHE_TTL_MS = 1800 * 1000;
const REFUSAL_TTL_MS = 24 * 3600 * 1000;
const RETRY_BASE_MS = 60_000;
const RETRY_MAX_MS = 1800_000;

function retryDelayMs(failures: number): number {
  const exponent = Math.max(0, failures - 1);
  return Math.min(RETRY_BASE_MS * 2 ** exponent, RETRY_MAX_MS);
}

function accountNeedsProbe(account: Account, nowMs: number): boolean {
  const { quota } = account;
  if (quota.state === 'unknown' || quota.checked_at === undefined || quota.recheck === true) {
    return true;
  }
  const checkedMs = quota.checked_at * 1000;
  if (checkedMs > nowMs) return true;
  const ageMs = nowMs - checkedMs;
  if (quota.failure !== undefined) return ageMs >= retryDelayMs(quota.failures ?? 1);
  switch (quota.state) {
    case 'ineligible':
      return ageMs >= REFUSAL_TTL_MS;
    case 'auth_failed':
    case 'parse_err':
    case 'timeout':
    case 'error':
      return ageMs >= retryDelayMs(quota.failures ?? 1);
    case 'ok':
    case 'no_keychain':
    case 'unsupported_region':
      return ageMs >= CACHE_TTL_MS;
  }
}

export function hasDueAccount(snapshot: AccountsSnapshot, nowMs: number): boolean {
  return snapshot.accounts.some((account) => accountNeedsProbe(account, nowMs));
}

/**
 * Decides whether a background quota check should spawn the core refresh command.
 * Shares a cross-window cooldown via cached `checked_at` timestamps and skips empty or
 * still-fresh snapshots so idle checks do not spawn unnecessary Python processes.
 */
export function needsAutoRefresh(
  snapshot: AccountsSnapshot | null,
  refreshedAtMs: number,
  nowMs: number,
): boolean {
  const lastCheckedMs =
    snapshot?.accounts.reduce((latest, account) => {
      const checkedMs = (account.quota.checked_at ?? 0) * 1000;
      return checkedMs <= nowMs ? Math.max(latest, checkedMs) : latest;
    }, 0) ?? 0;
  const lastRefreshedMs = refreshedAtMs <= nowMs ? refreshedAtMs : 0;
  const lastAttemptMs = Math.max(lastRefreshedMs, lastCheckedMs);
  if (lastAttemptMs > 0 && nowMs - lastAttemptMs < AUTO_REFRESH_COOLDOWN_MS) return false;
  if (snapshot === null) return true;
  if (snapshot.accounts.length === 0) return false;
  return hasDueAccount(snapshot, nowMs);
}
