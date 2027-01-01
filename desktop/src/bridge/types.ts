/**
 * Everything the interface needs from outside the webview. The real implementation talks to
 * the Rust backend; a simulated one backs browser previews and tests.
 *
 * [INPUT]
 * - domain/migration::MigrationPlan, MigrationUndone (POS: 从 agy-bar 迁移)
 * - domain/proxy::ProxyMode, ProxyStatus (POS: 网络代理规则)
 * - domain/terminal::CompactionMode, DisplayItem, DisplaySettings, TerminalStatus (POS: 终端命令与设置语义)
 * - domain/types::AccountsSnapshot, Health, RecentConversation, SessionRequest, SessionStatus (POS: 领域类型)
 * - domain/updateCheck::AgyCliVersion, ReleaseUpdate (POS: 更新检查的数据与节奏)
 * - domain/usage::UsageReports (POS: 用量报告的数据)
 * [OUTPUT]
 * - Bridge: 后端桥接口（含网络代理设置、会话代理控制、用量统计与剪贴板）
 * - SessionAttachment: 重连仍在运行的会话时返回的状态文件
 * - ClipboardContent: 系统剪贴板内容（文本、复制的文件、图片/视频或空）
 * - RefreshEvent / AddAccountEvent / AppAutoEvent / MenuAction / Unsubscribe: 事件与订阅类型
 * - AppSwitchStatus: 让 Antigravity 桌面应用改用某个账号的结果
 * - TraySummary: 托盘菜单的内容（当前槽位标签、各账号行、可选的更新提示）
 * [POS] 后端桥接口。前端对后端的全部要求：命令、系统剪贴板、网络代理设置、流式事件与订阅；真实桥与模拟桥都实现它。
 */

import type { MigrationPlan, MigrationUndone } from '../domain/migration';
import type { ProxyMode, ProxyStatus } from '../domain/proxy';
import type {
  CompactionMode,
  DisplayItem,
  DisplaySettings,
  TerminalStatus,
} from '../domain/terminal';
import type {
  AccountSubscription,
  AccountsSnapshot,
  Health,
  RecentConversation,
  SessionRequest,
  SessionStatus,
} from '../domain/types';
import type { AgyCliVersion, ReleaseUpdate } from '../domain/updateCheck';
import type { UsageReports } from '../domain/usage';

export type Unsubscribe = () => void;

/** What reattaching to a live session reports: its status file, null when it cannot be read. */
export interface SessionAttachment {
  status: SessionStatus | null;
}

/** What sits on the system clipboard: text, copied files, a picture/video, or nothing. */
export type ClipboardContent =
  | { kind: 'text'; text: string }
  | { kind: 'files'; paths: string[] }
  | { kind: 'media' }
  | { kind: 'empty' };

/**
 * How asking the Antigravity app to use an account ended. `needs_quit` changed nothing: the app is
 * running and was not allowed to be quit. `live` means the running app took the account without
 * being quit; `reopened` means it was quit, switched and started again.
 */
export type AppSwitchStatus = 'needs_quit' | 'switched' | 'reopened' | 'live' | 'unchanged';

export type RefreshEvent =
  | { event: 'progress'; position: number; total: number; email: string }
  | { event: 'warmup'; email: string }
  | { event: 'done' }
  | { event: 'yielded' }
  | { event: 'exit'; code: number | null };

export type AddAccountEvent =
  | { event: 'waiting' }
  | { event: 'url'; url: string; expires_in: number }
  | { event: 'added'; email: string; is_new: boolean; auth_method: string }
  | { event: 'error'; message: string }
  | { event: 'cancelled' }
  | { event: 'exit'; code: number | null };

/**
 * What the task that looks after the Antigravity app's account has to tell: `switched` moved the
 * app to `email`, `stuck` found it needing a move that no account could take. `message` is a
 * sentence for the user. `exit` ends the stream.
 */
export type AppAutoEvent =
  | { event: 'switched'; message: string; email: string }
  | { event: 'stuck'; message: string; email: string }
  | { event: 'exit'; code: number | null };

export type MenuAction =
  | 'accounts'
  | 'quit'
  | 'new-session'
  | 'close-session'
  | 'previous-session'
  | 'next-session'
  | 'refresh-quota'
  | 'terminal-settings';

export interface TraySummary {
  slot_label: string;
  lines: string[];
  update_label?: string;
}

export interface Bridge {
  health: () => Promise<Health>;
  /** The installed official agy CLI version and the newest one; unknown parts are null. */
  agyVersion: () => Promise<AgyCliVersion>;
  installHook: () => Promise<void>;
  accounts: () => Promise<AccountsSnapshot>;
  conversations: () => Promise<RecentConversation[]>;
  /** The model the conversation's last recorded turn ran on; empty when unknown. */
  conversationModel: (conversationId: string) => Promise<string>;
  /** The usage report of every period (today, 7 days, 30 days, all time), read in one go. */
  usage: () => Promise<UsageReports>;
  /**
   * Puts the account in a rotation group; an empty name takes it out of its group. Resolves with
   * the group it is in now, spelled as the core keeps it (a name matching an existing group
   * joins that group).
   */
  setRotationGroup: (email: string, group: string) => Promise<string | null>;
  /** Weighs the account from 1 to 100; resolves with the weight the core keeps. */
  setWeight: (email: string, weight: number) => Promise<number>;
  /** Gives the account a short name; an empty one takes it away. Resolves with the alias the core keeps. */
  setAlias: (email: string, alias: string) => Promise<string>;
  /**
   * Saves the local subscription and payment details; all fields empty removes them. Resolves
   * with what the core kept, or null when they were removed.
   */
  setSubscription: (
    email: string,
    subscription: AccountSubscription,
  ) => Promise<AccountSubscription | null>;
  removeAccount: (email: string) => Promise<void>;
  /** A running app is quit and reopened only when `quitRunning` says the user agreed to it. */
  switchApp: (email: string, quitRunning: boolean) => Promise<AppSwitchStatus>;
  /**
   * Chooses the rotation group the Antigravity app switches within by itself; an empty name
   * turns that off. Resolves with the group chosen, spelled as the core keeps it.
   */
  setAppAutoGroup: (group: string) => Promise<string | null>;
  /** The task that does the switching; events arrive through `onAppAuto`. Harmless to repeat. */
  startAppAuto: () => Promise<void>;
  stopAppAuto: () => Promise<void>;
  /** The terminal commands, as they are set up now. */
  terminalStatus: () => Promise<TerminalStatus>;
  /** Sets them up (`agy` runs agy-auto) and resolves with what is set up now. */
  terminalInstall: () => Promise<TerminalStatus>;
  terminalUninstall: () => Promise<TerminalStatus>;
  displaySettings: () => Promise<DisplaySettings>;
  /** Resolves with whether the item is on now; running sessions follow when agy starts next. */
  setDisplay: (item: DisplayItem, enabled: boolean) => Promise<boolean>;
  compactionSettings: () => Promise<CompactionMode>;
  /** Resolves with the chosen mode; new sessions follow at once, running ones when agy starts next. */
  setCompaction: (mode: CompactionMode) => Promise<CompactionMode>;
  /** What moving from agy-bar would do. Nothing is changed and no login is read. */
  migrationPreview: (accountsOnly: boolean) => Promise<MigrationPlan>;
  /** Moves, and resolves with the plan as it was carried out; `accountsOnly` leaves agy-bar as it is. */
  migrationApply: (accountsOnly: boolean) => Promise<MigrationPlan>;
  /** Puts back what the latest migration changed. */
  migrationRollback: () => Promise<MigrationUndone>;
  defaultDirectory: () => Promise<string>;
  pickDirectory: (start: string) => Promise<string | null>;
  openUrl: (url: string) => Promise<void>;
  /** Reads the system clipboard: copied files first, then text, then images/videos. */
  clipboardRead: () => Promise<ClipboardContent>;
  /** Writes text to the system clipboard (for terminal copy actions over OSC 52). */
  clipboardWrite: (text: string) => Promise<void>;
  /** How the network proxy setting stands, and the proxy it leads to right now. */
  proxyStatus: () => Promise<ProxyStatus>;
  /** Chooses automatic, manual (with the address) or no proxy; resolves with how it stands now. */
  proxySet: (mode: ProxyMode, url: string) => Promise<ProxyStatus>;
  /** Replaces the hosts that skip the proxy (none clears them). */
  proxyBypass: (hosts: string[]) => Promise<ProxyStatus>;

  /** Progress arrives through `onRefresh`; the promise settles once the run has started. */
  startRefresh: (force: boolean, email?: string) => Promise<void>;
  /** Progress arrives through `onAddAccount`. */
  startAddAccount: () => Promise<void>;
  submitAuthCode: (code: string) => Promise<void>;
  cancelAddAccount: () => Promise<void>;

  /** Resolves with the session id once the terminal is running; `onOutput` gets its bytes. */
  createSession: (request: SessionRequest, onOutput: (bytes: Uint8Array) => void) => Promise<string>;
  /** Ids of the sessions the backend process still runs, so a reloaded window can restore them. */
  liveSessionIds: () => Promise<string[]>;
  /**
   * Reconnects to a live session's output, replaying its recent output first. Resolves with what
   * the session reports now, or null once it has ended.
   */
  attachSession: (
    id: string,
    onOutput: (bytes: Uint8Array) => void,
  ) => Promise<SessionAttachment | null>;
  /** Asks a running session to move to another account in place. */
  swapSession: (id: string, account: string) => Promise<void>;
  writeSession: (id: string, data: string) => void;
  resizeSession: (id: string, cols: number, rows: number) => void;
  closeSession: (id: string) => void;
  /** Stops the session if live, then deletes its conversation data from disk. */
  deleteSession: (sessionId: string, conversationId: string) => Promise<void>;
  runningSessions: () => Promise<number>;
  quit: () => Promise<void>;
  /** Brings the main window forward to run the shared quit confirmation flow (tray popover). */
  requestQuit: () => Promise<void>;
  showMain?: () => Promise<void>;
  updateTray: (summary: TraySummary) => Promise<void>;
  checkUpdate: () => Promise<ReleaseUpdate | null>;
  prepareUpdate: (info: ReleaseUpdate) => Promise<string>;
  applyUpdate: () => Promise<void>;

  onRefresh: (handler: (event: RefreshEvent) => void) => Unsubscribe;
  onTraySync?: (handler: () => void) => Unsubscribe;
  onAddAccount: (handler: (event: AddAccountEvent) => void) => Unsubscribe;
  onAppAuto: (handler: (event: AppAutoEvent) => void) => Unsubscribe;
  onSessionStatus: (handler: (id: string, status: SessionStatus) => void) => Unsubscribe;
  onSessionExit: (handler: (id: string, code: number | null) => void) => Unsubscribe;
  /** The core's quota cache changed (live quota, a probe, or a quota error). */
  onQuotaChanged: (handler: () => void) => Unsubscribe;
  onMenu: (handler: (action: MenuAction) => void) => Unsubscribe;
  /** The window (or the app) was asked to close while sessions are still running. */
  onCloseRequested: (handler: () => void) => Unsubscribe;
}
