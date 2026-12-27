/**
 * Sample data for the simulated bridge: shaped like the core's answers.
 *
 * [INPUT]
 * - domain/accountTraits::WEIGHT_DEFAULT (POS: 账号的权重与别名)
 * - domain/types::Account, AccountsSnapshot, Model, ModelGroups, Quota, QuotaKey, RecentConversation (POS: 领域类型)
 * - domain/usage::UsageQuotaEstimate, UsageQuotaModel, UsageQuotaWindow (POS: 用量报告的数据)
 * [OUTPUT]
 * - account / quotaOf / sampleSnapshot / sampleConversations: 构造样例账号、额度、快照与最近会话
 * - STANDARD_LIST / GEMINI_4_LIST / STANDARD_MODELS / GEMINI_4_MODELS: 两种账号的模型清单
 * [POS] 模拟桥样例数据。模拟桥使用的账号、额度与模型清单样例，形状与核心的回答一致。
 */

import { WEIGHT_DEFAULT } from '../domain/accountTraits';
import type {
  Account,
  AccountsSnapshot,
  Model,
  ModelGroups,
  Quota,
  QuotaKey,
  RecentConversation,
} from '../domain/types';
import type {
  UsageQuotaEstimate,
  UsageQuotaModel,
  UsageQuotaWindow,
} from '../domain/usage';

const HOUR = 3_600_000;

function iso(offsetMs: number): string {
  return new Date(Date.now() + offsetMs).toISOString();
}

/** The models that share an account's quota, as its usage report names them. */
export const STANDARD_MODELS: ModelGroups = {
  gemini: ['Gemini 4 Hydrogen', 'Gemini 3.8 Flash'],
  claude: ['Claude Sonnet 4.6', 'Claude Opus 4.6', 'GPT-OSS 120B'],
};
export const GEMINI_4_MODELS: ModelGroups = {
  gemini: ['Gemini 4 Neon', 'Gemini 4 Carbon', 'Gemini 4 Hydrogen', 'Orchestrator (Neon)', 'Gemini 3.8 Flash'],
  claude: ['Claude Opus 5.5', 'Claude Sonnet 5.5', 'GPT-OSS 120B'],
};

/** What `agy models` prints for an ordinary account. */
export const STANDARD_LIST: Model[] = [
  { id: 'gemini-4-hydrogen-high', name: 'Gemini 4 Hydrogen (High)' },
  { id: 'gemini-4-hydrogen-xhigh', name: 'Gemini 4 Hydrogen (XHigh)' },
  { id: 'gemini-4-hydrogen-medium', name: 'Gemini 4 Hydrogen (Medium)' },
  { id: 'gemini-4-hydrogen-low', name: 'Gemini 4 Hydrogen (Low)' },
  { id: 'gemini-3.8-flash-high', name: 'Gemini 3.8 Flash (High)' },
  { id: 'gemini-3.8-flash-medium', name: 'Gemini 3.8 Flash (Medium)' },
  { id: 'gemini-3.8-flash-low', name: 'Gemini 3.8 Flash (Low)' },
  { id: 'claude-sonnet-4-6', name: 'Claude Sonnet 4.6 (Thinking)' },
  { id: 'claude-opus-4-6-thinking', name: 'Claude Opus 4.6 (Thinking)' },
  { id: 'gpt-oss-120b-medium', name: 'GPT-OSS 120B (Medium)' },
];

/** ...and for one that also gets the Gemini 4 Neon & Carbon models. */
export const GEMINI_4_LIST: Model[] = [
  { id: 'gemini-4-neon-high', name: 'Gemini 4 Neon (High)' },
  { id: 'gemini-4-neon-xhigh', name: 'Gemini 4 Neon (XHigh)' },
  { id: 'gemini-4-neon-medium', name: 'Gemini 4 Neon (Medium)' },
  { id: 'gemini-4-neon-low', name: 'Gemini 4 Neon (Low)' },
  { id: 'gemini-4-carbon-medium', name: 'Gemini 4 Carbon (Medium)' },
  { id: 'gemini-4-carbon-high', name: 'Gemini 4 Carbon (High)' },
  { id: 'gemini-4-carbon-low', name: 'Gemini 4 Carbon (Low)' },
  { id: 'gemini-4-argon-medium', name: 'Gemini 4 Argon (Medium)' },
  { id: 'gemini-4-argon-high', name: 'Gemini 4 Argon (High)' },
  { id: 'gemini-4-argon-low', name: 'Gemini 4 Argon (Low)' },
  { id: 'gemini-4-hydrogen-high', name: 'Gemini 4 Hydrogen (High)' },
  { id: 'gemini-4-hydrogen-xhigh', name: 'Gemini 4 Hydrogen (XHigh)' },
  { id: 'gemini-4-hydrogen-medium', name: 'Gemini 4 Hydrogen (Medium)' },
  { id: 'gemini-4-hydrogen-low', name: 'Gemini 4 Hydrogen (Low)' },
  { id: 'gemini-pro-orchestrator-neon', name: 'Orchestrator (Neon)' },
  { id: 'gemini-pro-orchestrator', name: 'Orchestrator (Carbon)' },
  { id: 'gemini-pro-orchestrator-argon', name: 'Orchestrator (Argon)' },
  { id: 'gemini-3.8-flash-high', name: 'Gemini 3.8 Flash (High)' },
  { id: 'gemini-3.8-flash-medium', name: 'Gemini 3.8 Flash (Medium)' },
  { id: 'gemini-3.8-flash-low', name: 'Gemini 3.8 Flash (Low)' },
  { id: 'claude-opus-5-5-low', name: 'Claude Opus 5.5 (Low)' },
  { id: 'claude-opus-5-5-medium', name: 'Claude Opus 5.5 (Medium)' },
  { id: 'claude-opus-5-5-high', name: 'Claude Opus 5.5 (High)' },
  { id: 'claude-sonnet-5-5-low', name: 'Claude Sonnet 5.5 (Low)' },
  { id: 'claude-sonnet-5-5-medium', name: 'Claude Sonnet 5.5 (Medium)' },
  { id: 'claude-sonnet-5-5-high', name: 'Claude Sonnet 5.5 (High)' },
  { id: 'gpt-oss-120b-medium', name: 'GPT-OSS 120B (Medium)' },
];

export function quotaOf(pcts: Record<QuotaKey, number>, models: ModelGroups = STANDARD_MODELS): Quota {
  const resets: Record<QuotaKey, number> = {
    g5: 2.3 * HOUR,
    c5: 3.1 * HOUR,
    gw: 52 * HOUR,
    cw: 52 * HOUR,
  };
  const buckets = Object.fromEntries(
    (Object.keys(pcts) as QuotaKey[]).map((key) => [
      key,
      { pct: pcts[key], reset: iso(resets[key]) },
    ]),
  );
  return { state: 'ok', checked_at: Date.now() / 1000 - 240, buckets, models };
}

/** The core lists an account's models in the same probe that reads its quota. */
export function account(email: string, overrides: Partial<Account> = {}): Account {
  const quota = overrides.quota ?? quotaOf({ gw: 100, g5: 100, cw: 100, c5: 100 });
  return {
    email,
    auth_method: 'consumer',
    has_login: true,
    rotation_group: 'Pro',
    weight: WEIGHT_DEFAULT,
    alias: '',
    quota,
    ...(quota.state === 'ok' ? { available_models: STANDARD_LIST } : {}),
    ...overrides,
  };
}

const sampleWindow = (
  units: number,
  low: number,
  high: number,
  rawFactor: number,
): UsageQuotaWindow => ({
  units,
  units_low: low,
  units_high: high,
  raw: Math.round(units * rawFactor),
  raw_low: Math.round(low * rawFactor),
  raw_high: Math.round(high * rawFactor),
});

function sampleQuotaModel(
  id: string,
  label: string,
  weight: number,
  rawFactor: number,
): UsageQuotaModel {
  const scale = 1 / weight;
  const week = 37_571_765 * scale;
  return {
    id,
    label,
    weight,
    windows: {
      '5h': sampleWindow(9_655_969 * scale, 9_000_909 * scale, 10_583_507 * scale, rawFactor),
      week: sampleWindow(week, 34_651_885 * scale, 41_083_953 * scale, rawFactor),
      month: sampleWindow(
        week * (30 / 7),
        34_651_885 * scale * (30 / 7),
        41_083_953 * scale * (30 / 7),
        rawFactor,
      ),
    },
  };
}

function sampleQuotaEstimate(): UsageQuotaEstimate {
  return {
    experimental: true,
    plan: 'Google AI Pro',
    calibrated_at: '2026-12-27',
    samples: 8,
    source: 'built-in',
    beta: 5.8,
    gamma: 0.0375,
    models: [
      sampleQuotaModel('gemini-4-neon', 'Gemini 4 Neon', 1, 6.97),
      sampleQuotaModel('gemini-4-helium', 'Gemini Helium', 0.49, 7.07),
    ],
    uncalibrated: ['Gemini 4 Carbon', 'Claude Sonnet 5.5'],
  };
}

export function sampleSnapshot(): AccountsSnapshot {
  return {
    slot_email: 'alice@gmail.com',
    app_email: 'bob.work@gmail.com',
    quota_estimates: sampleQuotaEstimate(),
    accounts: [
      account('alice@gmail.com', {
        tier: { id: 'g1-ultra-tier', name: 'Google AI Ultra' },
        quota: quotaOf({ gw: 92, g5: 78, cw: 100, c5: 100 }, GEMINI_4_MODELS),
        available_models: GEMINI_4_LIST,
      }),
      account('bob.work@gmail.com', {
        tier: { id: 'g1-pro-tier', name: 'Google AI Pro' },
        quota: quotaOf({ gw: 41, g5: 12, cw: 66, c5: 54 }),
        subscription: {
          plan: 'Google AI Pro (5 TB)',
          price: '¥720',
          period: 'month',
          next_payment: '2027-01-05',
          payment_card: '招商银行 Visa 尾号 1234',
        },
      }),
      account('carol@gmail.com', {
        tier: { id: 'free-tier', name: 'Antigravity' },
        rotation_group: null,
        quota: quotaOf({ gw: 100, g5: 100, cw: 23, c5: 8 }),
      }),
      account('dave@gmail.com', {
        tier: { id: 'g1-pro-tier', name: 'Google AI Pro' },
        quota: { state: 'auth_failed' },
      }),
    ],
  };
}

/** The conversations the new-session dialog offers to continue, newest first. */
export function sampleConversations(home: string): RecentConversation[] {
  return [
    {
      conversation_id: 'conv-recent-1',
      title: '重构会话认证与自动重试链路',
      cwd: `${home}/projects/demo`,
      updated_at: Date.now() / 1000 - 1800,
    },
    {
      conversation_id: 'conv-recent-2',
      title: '排查接口超时与连接池泄漏',
      cwd: `${home}/projects/api-gateway`,
      updated_at: Date.now() / 1000 - 7200,
    },
  ];
}
