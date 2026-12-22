/**
 * What the simulated bridge is built from and what tests can do to it.
 *
 * [INPUT]
 * - bridge/types::AppAutoEvent, Bridge, MenuAction (POS: 后端桥接口)
 * - domain/migration::MigrationPlan (POS: 从 agy-bar 迁移)
 * - domain/proxy::ProxySetting (POS: 网络代理规则)
 * - domain/terminal::DisplaySettings, TerminalStatus (POS: 终端命令)
 * - domain/types::AccountsSnapshot, Health, RecentConversation (POS: 领域类型)
 * - domain/updateCheck::AgyCliVersion, ReleaseUpdate (POS: 更新检查的数据与节奏)
 * - domain/usage::UsageReports (POS: 用量报告的数据)
 * [OUTPUT]
 * - MockOptions / MockApp: 模拟桥的选项与其中 Antigravity 应用的状态
 * - MockControls / MockBridge: 模拟桥的控制接口与带控制接口的桥
 * - Answer: 经过模拟延迟后给出回答
 * [POS] 模拟桥类型。模拟后端桥的选项与控制接口，供模拟桥本身与测试共用。
 */

import type { MigrationPlan } from '../domain/migration';
import type { ProxySetting } from '../domain/proxy';
import type { DisplaySettings, TerminalStatus } from '../domain/terminal';
import type { AccountsSnapshot, Health, RecentConversation } from '../domain/types';
import type { AgyCliVersion, ReleaseUpdate } from '../domain/updateCheck';
import type { UsageReports } from '../domain/usage';
import type { AppAutoEvent, Bridge, MenuAction } from './types';

/**
 * The simulated Antigravity app: not open, open and taking another account at once (`live`), or
 * open and only reopening with the user's consent (`reopen`).
 */
export type MockApp = 'closed' | 'live' | 'reopen';

/** Gives a value back the way the simulated backend does: after its artificial latency. */
export type Answer = <T>(value: T) => Promise<T>;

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
  /** The terminal commands at the start; defaults to a machine where they were never set up. */
  terminal?: TerminalStatus;
  /** What sessions show at the start; defaults to both on. */
  display?: DisplaySettings;
  /** What agy-bar left on the machine; defaults to nothing (it was never there). */
  agyBar?: MigrationPlan;
  /** The saved proxy setting at the start; defaults to off with no address. */
  proxy?: Partial<ProxySetting>;
  /** The proxy software the machine runs, which the automatic mode finds; defaults to none. */
  proxyFound?: string;
  /** A proxy the terminal environment already names, which wins over the setting. */
  proxyEnvironment?: string;
  /** The usage reports; defaults to a hundred days of made-up use. */
  usage?: UsageReports;
}

export interface MockControls {
  emitMenu: (action: MenuAction) => void;
  requestClose: () => void;
  /** Everything typed into each session, in order. */
  typed: Map<string, string[]>;
  closed: string[];
  /** Cancels whatever the simulation still has scheduled. */
  dispose: () => void;
  /** Plays an event of the simulated task that switches the Antigravity app's account. */
  emitAppAuto: (event: AppAutoEvent) => void;
  /** Whether that task is running. */
  appAutoRunning: () => boolean;
  /** The saved proxy setting as it is now. */
  proxy: () => ProxySetting;
  /** The terminal commands as they are now. */
  terminal: () => TerminalStatus;
  /** What sessions show now. */
  display: () => DisplaySettings;
  /** Each migration carried out, as whether it moved the accounts only. */
  migrations: () => boolean[];
}

export type MockBridge = Bridge & { controls: MockControls };
