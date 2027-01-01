/**
 * What the app remembers between runs, kept in localStorage. Anything unreadable falls back
 * to a default: a stale or damaged entry must never stop the app from starting.
 *
 * [INPUT]
 * - domain/palette::ColorAssignments (POS: 账号配色)
 * - domain/rotation::migrateStoredTarget (POS: 轮换分组)
 * - domain/session::normalizeSessionName (POS: 会话状态语义)
 * - terminal/theme::clampTerminalFontSize, TERMINAL_FONT_SIZE, TerminalAppearance (POS: 终端外观)
 * [OUTPUT]
 * - loadLaunch / saveLaunch / LaunchPrefs: 上次启动的目录、账号与模型，及最近用过的目录与代理；
 *   读出的账号里，存储的裸 `auto` 已读作 `auto:默认`
 * - rememberRecentProxy: 把一个代理记进最近用过的代理
 * - takeLegacyProxy / forgetLegacyProxy: 本应用里保存的默认代理（`defaultProxy`），交给核心之后就忘掉
 * - loadMigrationDeclined / saveMigrationDeclined: 用户是否选了不再主动提示从 agy-bar 迁移
 * - loadColors / saveColors: 账号颜色
 * - loadAccountSort / saveAccountSort: 账号列表排序（有可用额度的家族优先，或按周限重置时间最近）
 * - ColumnWidths: 两侧栏宽度的组合
 * - state/prefs::SIDEBAR_WIDTH_DEFAULT / SIDEBAR_WIDTH_MIN / SIDEBAR_WIDTH_MAX / WORKBENCH_MIN_WIDTH:
 *   会话栏宽度与工作台最小宽度
 * - loadSidebarWidth / saveSidebarWidth / clampSidebarWidth / fitSidebarWidth: 会话栏宽度，夹在
 *   SIDEBAR_WIDTH_MIN 与 SIDEBAR_WIDTH_MAX 之间（默认 SIDEBAR_WIDTH_DEFAULT），并给中间工作台留出
 *   WORKBENCH_MIN_WIDTH
 * - loadSidebarCollapsed / saveSidebarCollapsed: 会话栏是否收起成图标条
 * - QUOTA_WIDTH_DEFAULT / QUOTA_WIDTH_MIN / QUOTA_WIDTH_MAX: 额度栏宽度
 * - loadQuotaWidth / saveQuotaWidth / clampQuotaWidth / fitQuotaWidth: 额度栏宽度，夹在 QUOTA_WIDTH_MIN 与
 *   QUOTA_WIDTH_MAX 之间（默认 QUOTA_WIDTH_DEFAULT），并给中间工作台留出 WORKBENCH_MIN_WIDTH
 * - loadQuotaCollapsed / saveQuotaCollapsed: 额度栏是否收起成图标条
 * - SIDE_RAIL_WIDTH: 收起后的侧栏图标条宽度
 * - fitColumns: 按窗口宽度同时收紧两侧栏，尽量保持中间工作台的最小宽度
 * - loadTerminalAppearance / saveTerminalAppearance / loadTerminalFontSize / saveTerminalFontSize:
 *   终端外观与字号
 * - loadTerminalGpu / saveTerminalGpu: 终端是否允许用 GPU 绘制（默认允许）
 * - loadSavedSessions / saveSavedSessions / SavedSession: 上次运行时有对话的会话，供下次启动时恢复
 *   （含用户自定义的会话名与可选的最近活跃时间）；读出的会话里，存储的裸 `auto` 已读作 `auto:默认`
 * - loadPendingResume / savePendingResume / takePendingResume: 下次启动时自动续聊的会话 id，只生效一次
 * [POS] 本地偏好。用 localStorage 记住上次的启动选择、最近用过的代理、账号颜色、会话栏与额度栏的宽度和显隐、
 *       终端外观与 GPU 绘制、是否不再提示迁移、待恢复的会话（含自定义会话名）与待自动续聊的会话；读不出来就用默认值，
 *       绝不阻止应用启动。保存下来的账号目标在这里统一读成带分组名的写法，下次保存时落盘的就是该写法。
 */

import type { ColorAssignments } from '../domain/palette';
import type { AccountSort } from '../domain/quota';
import { migrateStoredTarget } from '../domain/rotation';
import { normalizeSessionName } from '../domain/session';
import {
  clampTerminalFontSize,
  TERMINAL_FONT_SIZE,
  type TerminalAppearance,
} from '../terminal/theme';

const PREFIX = 'agy.';
const MAX_RECENT = 6;
const MAX_RECENT_PROXIES = 4;

function forget(key: string): void {
  try {
    localStorage.removeItem(PREFIX + key);
  } catch {
    // Storage unavailable: there is nothing remembered to forget.
  }
}

function read<T>(key: string, accepts: (value: unknown) => value is T, fallback: T): T {
  try {
    const raw = localStorage.getItem(PREFIX + key);
    if (raw === null) return fallback;
    const parsed: unknown = JSON.parse(raw);
    return accepts(parsed) ? parsed : fallback;
  } catch {
    return fallback;
  }
}

function write(key: string, value: unknown): void {
  try {
    localStorage.setItem(PREFIX + key, JSON.stringify(value));
  } catch {
    // Storage full or unavailable: the setting is simply not remembered.
  }
}

const isString = (value: unknown): value is string => typeof value === 'string';
const isBoolean = (value: unknown): value is boolean => typeof value === 'boolean';
const isNumber = (value: unknown): value is number =>
  typeof value === 'number' && Number.isFinite(value);
const isStringArray = (value: unknown): value is string[] =>
  Array.isArray(value) && value.every(isString);
const isColorMap = (value: unknown): value is ColorAssignments =>
  typeof value === 'object' &&
  value !== null &&
  Object.values(value).every((entry) => typeof entry === 'number');

export const SIDEBAR_WIDTH_DEFAULT = 260;
export const SIDEBAR_WIDTH_MIN = 240;
export const SIDEBAR_WIDTH_MAX = 440;
export const QUOTA_WIDTH_DEFAULT = 280;
export const QUOTA_WIDTH_MIN = 260;
export const QUOTA_WIDTH_MAX = 420;
/** Width of a hidden side column, the rail that keeps its reopen control visible. */
export const SIDE_RAIL_WIDTH = 28;
/** Narrowest width the middle CLI workbench may be squeezed to while side columns resize. */
export const WORKBENCH_MIN_WIDTH = 540;

export interface ColumnWidths {
  left: number;
  right: number;
}

export function clampSidebarWidth(width: number): number {
  return Math.min(SIDEBAR_WIDTH_MAX, Math.max(SIDEBAR_WIDTH_MIN, Math.round(width)));
}

export function clampQuotaWidth(width: number): number {
  return Math.min(QUOTA_WIDTH_MAX, Math.max(QUOTA_WIDTH_MIN, Math.round(width)));
}

/** Narrows a dragged session column so the workbench keeps its minimum width beside the quota column. */
export function fitSidebarWidth(
  windowWidth: number,
  width: number,
  quotaWidth: number,
  quotaCollapsed: boolean,
): number {
  const quotaTrack = quotaCollapsed ? SIDE_RAIL_WIDTH : clampQuotaWidth(quotaWidth);
  const max = Math.min(SIDEBAR_WIDTH_MAX, windowWidth - quotaTrack - WORKBENCH_MIN_WIDTH);
  return clampSidebarWidth(Math.min(width, Math.max(SIDEBAR_WIDTH_MIN, max)));
}

/** Narrows a dragged quota column so the workbench keeps its minimum width beside the session column. */
export function fitQuotaWidth(
  windowWidth: number,
  width: number,
  sidebarWidth: number,
  sidebarCollapsed: boolean,
): number {
  const sidebarTrack = sidebarCollapsed ? SIDE_RAIL_WIDTH : clampSidebarWidth(sidebarWidth);
  const max = Math.min(QUOTA_WIDTH_MAX, windowWidth - sidebarTrack - WORKBENCH_MIN_WIDTH);
  return clampQuotaWidth(Math.min(width, Math.max(QUOTA_WIDTH_MIN, max)));
}

/**
 * Fits the two side tracks into the window. Stored widths stay untouched; only the drawn tracks give
 * way, so growing the window again brings back the width the user picked.
 */
export function fitColumns(
  windowWidth: number,
  sidebarWidth: number,
  quotaWidth: number,
  sidebarCollapsed: boolean,
  quotaCollapsed: boolean,
): ColumnWidths {
  let left = sidebarCollapsed ? SIDE_RAIL_WIDTH : clampSidebarWidth(sidebarWidth);
  let right = quotaCollapsed ? SIDE_RAIL_WIDTH : clampQuotaWidth(quotaWidth);
  const leftMin = sidebarCollapsed ? SIDE_RAIL_WIDTH : SIDEBAR_WIDTH_MIN;
  const rightMin = quotaCollapsed ? SIDE_RAIL_WIDTH : QUOTA_WIDTH_MIN;
  let excess = left + right - (windowWidth - WORKBENCH_MIN_WIDTH);
  if (excess <= 0) return { left, right };
  const fromLeft = Math.min(excess, left - leftMin);
  left -= fromLeft;
  excess -= fromLeft;
  right -= Math.min(excess, right - rightMin);
  return { left, right };
}

export const loadSidebarWidth = (): number =>
  clampSidebarWidth(read('sidebarWidth', isNumber, SIDEBAR_WIDTH_DEFAULT));
export const saveSidebarWidth = (width: number): void => {
  write('sidebarWidth', clampSidebarWidth(width));
};

export const loadQuotaWidth = (): number =>
  clampQuotaWidth(read('quotaWidth', isNumber, QUOTA_WIDTH_DEFAULT));
export const saveQuotaWidth = (width: number): void => {
  write('quotaWidth', clampQuotaWidth(width));
};

export const loadSidebarCollapsed = (): boolean => read('sidebarCollapsed', isBoolean, false);
export const saveSidebarCollapsed = (collapsed: boolean): void => {
  write('sidebarCollapsed', collapsed);
};

export const loadQuotaCollapsed = (): boolean => read('quotaCollapsed', isBoolean, false);
export const saveQuotaCollapsed = (collapsed: boolean): void => {
  write('quotaCollapsed', collapsed);
};

const isTerminalAppearance = (value: unknown): value is TerminalAppearance =>
  value === 'auto' || value === 'dark' || value === 'light';

export const loadTerminalAppearance = (): TerminalAppearance =>
  read('terminalAppearance', isTerminalAppearance, 'auto');
export const saveTerminalAppearance = (appearance: TerminalAppearance): void => {
  write('terminalAppearance', appearance);
};

export const loadTerminalGpu = (): boolean => read('terminalGpu', isBoolean, true);
export const saveTerminalGpu = (allowed: boolean): void => {
  write('terminalGpu', allowed);
};

export const loadTerminalFontSize = (): number =>
  clampTerminalFontSize(read('terminalFontSize', isNumber, TERMINAL_FONT_SIZE));
export const saveTerminalFontSize = (size: number): void => {
  write('terminalFontSize', clampTerminalFontSize(size));
};

/**
 * The default proxy this app keeps in localStorage, handed to the core at start.
 * The network proxy is a setting of the core, shared with the terminal.
 */
export const takeLegacyProxy = (): string => read('defaultProxy', isString, '');

export function forgetLegacyProxy(): void {
  forget('defaultProxy');
  forget('proxy');
}

export function rememberRecentProxy(proxy: string): void {
  const recent = [
    proxy,
    ...read('recentProxies', isStringArray, []).filter((item) => item !== proxy),
  ];
  write('recentProxies', recent.slice(0, MAX_RECENT_PROXIES));
}

export interface LaunchPrefs {
  cwd: string;
  recent: string[];
  account: string;
  model: string;
  recentProxies: string[];
}

export function loadLaunch(): LaunchPrefs {
  return {
    cwd: read('cwd', isString, ''),
    recent: read('recent', isStringArray, []),
    account: migrateStoredTarget(read('account', isString, '')),
    model: read('model', isString, ''),
    recentProxies: read('recentProxies', isStringArray, []),
  };
}

/** Remembers what a session started with; its own proxy, if it had one, goes among the recent ones. */
export function saveLaunch(choice: {
  cwd: string;
  account: string;
  model: string;
  proxy?: string;
}): void {
  const recent = [choice.cwd, ...read('recent', isStringArray, []).filter((dir) => dir !== choice.cwd)];
  write('cwd', choice.cwd);
  write('recent', recent.slice(0, MAX_RECENT));
  write('account', choice.account);
  write('model', choice.model);
  if (choice.proxy) rememberRecentProxy(choice.proxy);
}

export const loadMigrationDeclined = (): boolean => read('migrationDeclined', isBoolean, false);
export const saveMigrationDeclined = (declined: boolean): void => {
  write('migrationDeclined', declined);
};

export const loadColors = (): ColorAssignments => read('colors', isColorMap, {});
export const saveColors = (colors: ColorAssignments): void => {
  write('colors', colors);
};

const isAccountSort = (value: unknown): value is AccountSort =>
  value === 'quota' || value === 'weekly';

/** How account lists are ordered: the default quota-first display order, or by weekly reset time. */
export const loadAccountSort = (): AccountSort => read('accountSort', isAccountSort, 'quota');
export const saveAccountSort = (sort: AccountSort): void => {
  write('accountSort', sort);
};

export interface SavedSession {
  id: string;
  /** The automatic title: the conversation title, else the folder name. */
  title: string;
  /** A name the user gave the session in the app; absent to follow the conversation title. */
  customTitle?: string;
  cwd: string;
  account: string;
  model: string;
  proxy?: string;
  conversationId: string;
  lastAccount: string;
  /** Last time the session was active, epoch ms; absent when unknown (older saved sessions). */
  lastActiveAt?: number;
}

function isSavedSession(value: unknown): value is SavedSession {
  if (typeof value !== 'object' || value === null) return false;
  const item = value as Record<string, unknown>;
  return (
    isString(item.id) &&
    isString(item.title) &&
    (item.customTitle === undefined || isString(item.customTitle)) &&
    isString(item.cwd) &&
    isString(item.account) &&
    isString(item.model) &&
    (item.proxy === undefined || isString(item.proxy)) &&
    isString(item.conversationId) &&
    item.conversationId !== '' &&
    isString(item.lastAccount) &&
    (item.lastActiveAt === undefined ||
      (isNumber(item.lastActiveAt) && item.lastActiveAt >= 0))
  );
}

const isSavedSessionList = (value: unknown): value is SavedSession[] =>
  Array.isArray(value) && value.every(isSavedSession);

export const loadSavedSessions = (): SavedSession[] =>
  read('sessions', isSavedSessionList, []).map((session) => {
    const { customTitle, ...rest } = session;
    const normalized = normalizeSessionName(customTitle ?? '');
    return {
      ...rest,
      account: migrateStoredTarget(session.account),
      ...(normalized !== '' ? { customTitle: normalized } : {}),
    };
  });
export const saveSavedSessions = (sessions: readonly SavedSession[]): void => {
  write('sessions', sessions);
};

/** Ids of the sessions the user chose to continue automatically at the next launch. */
export const loadPendingResume = (): string[] => read('pendingResume', isStringArray, []);
export const savePendingResume = (ids: readonly string[]): void => {
  const unique = [...new Set(ids.filter((id) => id !== ''))];
  if (unique.length === 0) forget('pendingResume');
  else write('pendingResume', unique);
};
/** Reads and clears the pending choice in one step, so each selection resumes only once. */
export const takePendingResume = (): string[] => {
  const ids = loadPendingResume();
  forget('pendingResume');
  return ids;
};
