/**
 * Shapes of what the Python core reports (`agy-core`), plus the app's own session model.
 *
 * [INPUT] 无项目内依赖
 * [OUTPUT]
 * - Account / Quota / Bucket / Model / Session 等类型
 * - AUTO: 自动轮换的账号标记
 * [POS] 领域类型。账号、额度、模型、会话与健康检查的数据形状，与核心的 JSON 一致。
 */

import type {
  AcpConfigOptionValue,
  AcpModeOption,
  ComposerDraft,
  ContextUsage,
  PendingElicitation,
  PendingPermission,
  SlashCommand,
  TimelineItem,
} from './acp';

export const AUTO = 'auto';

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
  /** Verification URL returned by Google when an account is ineligible pending verification. */
  verify_url?: string;
}

export interface TierInfo {
  id: string;
  name: string;
}

export interface Account {
  email: string;
  auth_method: string;
  has_login: boolean;
  in_rotation: boolean;
  quota: Quota;
  tier?: TierInfo;
  region_code?: string;
  default_model?: string;
  /** The models agy lets this account select; absent until agy has listed them for it. */
  available_models?: Model[];
}

export interface AccountsSnapshot {
  slot_email: string | null;
  accounts: Account[];
}

export interface Model {
  id: string;
  name: string;
  tag?: string;
}

export interface Health {
  agy_installed: boolean;
  hook_problem: string | null;
  recovered_login: boolean;
}

export type SessionState = 'starting' | 'running' | 'switching' | 'exhausted' | 'failed';
export type SessionActivity = 'idle' | 'busy';
export type ConnectionProblem = 'auth' | 'network';

export interface SessionStatus {
  mode: 'pinned' | 'auto';
  model: string;
  thought_level?: string;
  permission_mode?: string;
  account: string;
  state: SessionState;
  conversation_id: string;
  title?: string;
  activity?: SessionActivity;
  message: string;
  updated_at: number;
  connection_problem?: ConnectionProblem;
  connection_problem_at?: number;
}

export interface Session {
  id: string;
  title: string;
  cwd: string;
  /** What was asked for: `auto` or an account's e-mail. */
  account: string;
  /** Selected model id; empty for agy's default. */
  model: string;
  thoughtLevel: string;
  permissionMode: string;
  availableModels: AcpConfigOptionValue[];
  thoughtLevels: AcpConfigOptionValue[];
  availableModes: AcpModeOption[];
  slashCommands: SlashCommand[];
  contextUsage?: ContextUsage;
  /** Optional proxy URL configured for this session. */
  proxy?: string;
  status: SessionStatus | null;
  ready: boolean;
  replaying: boolean;
  activeTurnId?: string;
  timeline: TimelineItem[];
  pendingPermissions: PendingPermission[];
  pendingElicitations: PendingElicitation[];
  draft: ComposerDraft;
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
  mode?: string;
  thought_level?: string;
  cwd: string;
  load_id?: string;
  resume_id?: string;
  proxy?: string;
}
