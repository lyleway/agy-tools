/**
 * [INPUT]
 * - domain/acp::AcpCommand, AcpEvent (POS: ACP 命令与事件类型)
 * - domain/types::AccountsSnapshot, Health, RecentConversation, SessionRequest (POS: 领域类型)
 * - domain/updateCheck::ReleaseUpdate (POS: 更新检查)
 * [OUTPUT]
 * - Bridge / TraySummary / FileDragEvent / Unsubscribe / AddAccountEvent / RefreshEvent / MenuAction: 前后端通信桥接口
 * [POS] 后端桥接口。规定前端能向桌面后端发起的全部调用与可订阅的全部事件，支持实时 Tauri 桥与模拟桥。
 */

import type { AcpCommand, AcpEvent } from '../domain/acp';
import type { AccountsSnapshot, Health, RecentConversation, SessionRequest } from '../domain/types';
import type { ReleaseUpdate } from '../domain/updateCheck';

export type Unsubscribe = () => void;

export interface TraySummary {
  slot_label: string;
  lines: string[];
  update_label?: string;
}

export type RefreshEvent =
  | { event: 'progress'; position: number; total: number; email: string }
  | { event: 'done' }
  | { event: 'yielded' }
  | { event: 'exit'; code: number | null };

export type AddAccountEvent =
  | { event: 'waiting' }
  | { event: 'url'; url: string; expires_in: number }
  | { event: 'added'; email: string; is_new: boolean; auth_method: string }
  | { event: 'cancelled' }
  | { event: 'error'; message: string }
  | { event: 'exit'; code: number | null };

export type FileDragEvent =
  | { kind: 'enter'; paths: string[] }
  | { kind: 'over' }
  | { kind: 'leave' }
  | { kind: 'drop'; paths: string[] };

export type MenuAction =
  | 'new-session'
  | 'close-session'
  | 'previous-session'
  | 'next-session'
  | 'accounts'
  | 'refresh-quota'
  | 'open-update'
  | 'quit';

export interface Bridge {
  health: () => Promise<Health>;
  installHook: () => Promise<{ changed: boolean }>;
  accounts: () => Promise<AccountsSnapshot>;
  conversations: (limit?: number) => Promise<RecentConversation[]>;
  setRotation: (email: string, inRotation: boolean) => Promise<void>;
  removeAccount: (email: string) => Promise<void>;
  defaultDirectory: () => Promise<string>;
  pickDirectory: (defaultPath?: string) => Promise<string | null>;
  pickFiles: (defaultPath?: string) => Promise<string[] | null>;
  openUrl: (url: string) => Promise<void>;
  /** Validates `proxy`, updates backend default proxy and returns normalized URL (or `""`). */
  setDefaultProxy: (proxy: string) => Promise<string>;

  startRefresh: (force: boolean, email?: string) => Promise<boolean>;
  startAddAccount: () => Promise<void>;
  submitAuthCode: (code: string) => Promise<void>;
  cancelAddAccount: () => Promise<void>;

  /** Starts a supervised `agy acp` session; streams normalized `AcpEvent` lines to `onEvent`. */
  createSession: (request: SessionRequest, onEvent: (event: AcpEvent) => void) => Promise<string>;
  sendAcpCommand: (id: string, command: AcpCommand) => Promise<void>;
  closeSession: (id: string) => void;
  runningSessions: () => Promise<number>;
  notifyDesktop: (title: string, body: string) => void;
  readImagePreview: (path: string) => Promise<string>;
  quit: () => Promise<void>;
  requestQuit?: () => Promise<void>;
  updateTray: (summary: TraySummary) => Promise<void>;
  showMain: () => Promise<void>;
  /** Checks GitHub Releases for a newer desktop version; `null` when already current. */
  checkUpdate: () => Promise<ReleaseUpdate | null>;
  /** Downloads and verifies the update archive, returning its version when staged. */
  prepareUpdate: (update: ReleaseUpdate) => Promise<string>;
  /** Spawns the helper that replaces the app bundle, shuts down children and exits. */
  applyUpdate: () => Promise<void>;

  onRefresh: (handler: (event: RefreshEvent) => void) => Unsubscribe;
  onAddAccount: (handler: (event: AddAccountEvent) => void) => Unsubscribe;
  onFileDrag: (handler: (event: FileDragEvent) => void) => Unsubscribe;
  onTraySync?: (handler: () => void) => Unsubscribe;
  onMenu: (handler: (action: MenuAction) => void) => Unsubscribe;
  onCloseRequested: (handler: () => void) => Unsubscribe;
}
