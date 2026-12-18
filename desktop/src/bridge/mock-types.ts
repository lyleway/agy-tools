/**
 * What the simulated bridge is built from and what tests can do to it.
 *
 * [INPUT]
 * - bridge/types::AppAutoEvent, Bridge, MenuAction (POS: 后端桥接口)
 * - domain/types::AccountsSnapshot, Health, RecentConversation (POS: 领域类型)
 * - domain/updateCheck::AgyCliVersion, ReleaseUpdate (POS: 更新检查的数据与节奏)
 * [OUTPUT]
 * - MockOptions / MockApp: 模拟桥的选项与其中 Antigravity 应用的状态
 * - MockControls / MockBridge: 模拟桥的控制接口与带控制接口的桥
 * [POS] 模拟桥类型。模拟后端桥的选项与控制接口，供模拟桥本身与测试共用。
 */

import type { AccountsSnapshot, Health, RecentConversation } from '../domain/types';
import type { AgyCliVersion, ReleaseUpdate } from '../domain/updateCheck';
import type { AppAutoEvent, Bridge, MenuAction } from './types';

/**
 * The simulated Antigravity app: not open, open and taking another account at once (`live`), or
 * open and only reopening with the user's consent (`reopen`).
 */
export type MockApp = 'closed' | 'live' | 'reopen';

export interface MockOptions {
  /** Artificial latency of every call, in milliseconds. */
  delay?: number;
  snapshot?: AccountsSnapshot;
  health?: Health;
  homeDirectory?: string;
  conversations?: RecentConversation[];
  conversationModels?: Record<string, string>;
  update?: ReleaseUpdate | null;
  agyVersion?: AgyCliVersion;
  /** Defaults to `closed`. */
  app?: MockApp;
}

export interface MockControls {
  emitMenu: (action: MenuAction) => void;
  requestClose: () => void;
  /** Everything typed into each session, in order. */
  typed: Map<string, string[]>;
  closed: string[];
  /** Cancels whatever the simulation still has scheduled. */
  dispose: () => void;
  /** Most recent default proxy applied via `setDefaultProxy`. */
  getDefaultProxy: () => string;
  /** Plays an event of the simulated task that switches the Antigravity app's account. */
  emitAppAuto: (event: AppAutoEvent) => void;
  /** Whether that task is running. */
  appAutoRunning: () => boolean;
}

export type MockBridge = Bridge & { controls: MockControls };
