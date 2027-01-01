/**
 * Shapes of what the Python core reports (`agy-core`), plus the app's own session model.
 *
 * [INPUT] 无项目内依赖
 * [OUTPUT]
 * - Account / AccountsSnapshot / TierInfo / SubscriptionPeriod / AccountSubscription / Quota / Bucket /
 *   QuotaState / QuotaKey / Family / ModelGroups: 账号、订阅档案、额度与模型分组的数据形状
 * - WarmupStatus / WarmupState: 每周额度预热状态的数据形状
 * - Model / Health / RecentConversation: 模型、健康检查与最近对话
 * - Session / SessionStatus / SessionContext / SessionState / SessionActivity / ConnectionProblem / SessionRequest:
 *   会话（含应用本地的自定义会话名与最近活跃时间）、核心报告的会话状态与模型回报的上下文读数
 * [POS] 领域类型。账号、额度、模型、会话与健康检查的数据形状，与核心的 JSON 一致；`Session` 另带只在本机保存的自定义名。
 */

import type { UsageQuotaEstimate } from './usage';

export type Family = 'gemini' | 'claude';
export type QuotaKey = 'gw' | 'g5' | 'cw' | 'c5';

export type QuotaState =
  | 'unknown'
  | 'ok'
  | 'no_keychain'
  | 'ineligible'
  | 'unsupported_region'
  | 'parse_err'
  | 'auth_failed'
  | 'timeout'
  | 'error';

export interface Bucket {
  /** Share of the allowance still available, 0-100; negative when unknown. */
  pct: number;
  /** When the window resets, as an ISO timestamp. */
  reset: string;
}

/** The models of each family, by their names in agy's own usage report. */
export type ModelGroups = Partial<Record<Family, string[]>>;

export interface Quota {
  state: QuotaState;
  checked_at?: number;
  buckets?: Partial<Record<QuotaKey, Bucket>>;
  /** The models this account may use; absent until agy has listed them for it. */
  models?: ModelGroups;
  /** Seconds the numbers above are older than the newest (failed) attempt. */
  stale_for?: number;
  failure?: QuotaState;
  failures?: number;
  /** The saved answer cannot be trusted, so the account is checked again at once. */
  recheck?: boolean;
  /** Verification URL returned by Google when an account is ineligible pending verification. */
  verify_url?: string;
}

export interface TierInfo {
  id: string;
  name: string;
}

/** Weekly warmup state reported by the core for one account and family. */
export type WarmupStatus = 'pending' | 'warming' | 'warmed';

export interface WarmupState {
  status: WarmupStatus;
  /** Epoch seconds when a cooling-down pending warmup may run again; absent when ready now. */
  retry_at?: number;
}

/** How often a subscription is billed; empty when the user did not set it. */
export type SubscriptionPeriod = '' | 'month' | 'year';

/** One account's local subscription and payment details, filled in by the user from Google's page. */
export interface AccountSubscription {
  /** Plan name, e.g. Google AI Pro (5 TB); empty when not set. */
  plan: string;
  /** Price with its currency, e.g. ¥720; empty when not set. */
  price: string;
  period: SubscriptionPeriod;
  /** Next payment date as YYYY-MM-DD; empty when not set. */
  next_payment: string;
  /** Payment card label or last digits; never a full card number. */
  payment_card: string;
}

export interface Account {
  email: string;
  auth_method: string;
  has_login: boolean;
  /** The rotation group the account is in; null when it is in none and so never rotates. */
  rotation_group: string | null;
  /** How strongly automatic switching prefers the account within its group, 1 to 100. */
  weight: number;
  /** The short name that stands for the account in commands; empty when it has none. */
  alias: string;
  /** Local subscription and payment details; absent until the user fills them in. */
  subscription?: AccountSubscription;
  quota: Quota;
  tier?: TierInfo;
  /** The models agy lets this account select; absent until agy has listed them for it. */
  available_models?: Model[];
  /** Automatic weekly warmup state of each family; absent when nothing should be shown. */
  warmup?: Partial<Record<Family, WarmupState>>;
}

export interface AccountsSnapshot {
  slot_email: string | null;
  accounts: Account[];
  /** Experimental per-account quota estimates; absent from older cores or an empty snapshot. */
  quota_estimates?: UsageQuotaEstimate;
  /**
   * The account the Antigravity app is signed in with. Absent where this app cannot switch it
   * and while the app has no login (or one that cannot be read).
   */
  app_email?: string;
  /**
   * The rotation group the Antigravity app switches within by itself. Absent while none is
   * chosen, or once the chosen group has no account left.
   */
  app_auto_group?: string;
}

export interface Model {
  id: string;
  name: string;
}

export interface Health {
  agy_installed: boolean;
  /** Where the core found agy, or looked for it when it is missing. */
  agy_path: string;
  hook_problem: string | null;
}

export type SessionState = 'starting' | 'running' | 'switching' | 'exhausted' | 'failed';
/**
 * What a running session is doing: working, or waiting for an approval (`confirm`), an answer
 * (`input`) or a review (`review`); `subagent` when only a subagent runs.
 */
export type SessionActivity =
  | 'starting'
  | 'idle'
  | 'working'
  | 'subagent'
  | 'confirm'
  | 'input'
  | 'review'
  | 'error';
export type ConnectionProblem = 'auth' | 'network';

/** The prompt tokens the last model request reported, against the length agy compacts it at. */
export interface SessionContext {
  used: number;
  compacts_at: number;
  /** The model's whole window; 0 when agy does not say. */
  window: number;
}

export interface SessionStatus {
  mode: 'pinned' | 'auto';
  model: string;
  account: string;
  state: SessionState;
  conversation_id: string;
  title?: string;
  activity?: SessionActivity;
  /** How many subagents run in the session, whatever it is doing. */
  subagents?: number;
  /** Absent until agy has said how long the conversation is. */
  context?: SessionContext;
  message: string;
  updated_at: number;
  connection_problem?: ConnectionProblem;
  connection_problem_at?: number;
}

export interface Session {
  id: string;
  /** The name shown: the user's custom name, else the conversation title or folder name. */
  title: string;
  /** A name the user gave the session in the app; absent to follow its conversation title. */
  customTitle?: string;
  cwd: string;
  /** What was asked for: `auto:<group>` (see domain/rotation) or an account's e-mail. */
  account: string;
  /** A model id; empty for agy's default. */
  model: string;
  /** Optional proxy URL configured for this session. */
  proxy?: string;
  /** Conversation asked for when reopening a saved session, kept until status reports one. */
  resumeConversationId?: string;
  status: SessionStatus | null;
  /** Last time the session was active, epoch ms; absent until known. */
  lastActiveAt?: number;
  /** Set once the process has ended; `null` when it left no exit code. */
  exitCode?: number | null;
  /** Set when a background session finishes a turn, stops, or needs attention. */
  unread?: boolean;
  /** Timestamp (`connection_problem_at`) of a connection alert the user explicitly dismissed. */
  dismissedProblemAt?: number;
}

export interface RecentConversation {
  conversation_id: string;
  title: string;
  cwd: string;
  updated_at: number;
}

export interface SessionRequest {
  account: string;
  model: string;
  cwd: string;
  resume: string;
  proxy: string;
  cols: number;
  rows: number;
}
