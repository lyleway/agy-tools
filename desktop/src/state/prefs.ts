/**
 * What the app remembers between runs in `localStorage`. Corrupt or unknown entries fall back cleanly.
 *
 * [INPUT]
 * - domain/palette::ColorAssignments (POS: 账号配色)
 * - domain/types::AUTO (POS: 领域类型)
 * [OUTPUT]
 * - loadLaunch / saveLaunch / loadDefaultProxy / saveDefaultProxy / loadColors / saveColors
 * - loadUiAppearance / saveUiAppearance / loadChatFontSize / saveChatFontSize
 * - loadSavedSessions / saveSavedSessions / UiAppearance / LaunchPrefs / SavedSession
 * [POS] 本地偏好。用 localStorage 记住上次启动选择、默认代理、界面外观与字号、账号颜色与历史标签页。
 */

import type { ColorAssignments } from '../domain/palette';
import { AUTO } from '../domain/types';

export type UiAppearance = 'auto' | 'dark' | 'light';

export const CHAT_FONT_SIZE_DEFAULT = 14;
export const CHAT_FONT_SIZE_MIN = 12;
export const CHAT_FONT_SIZE_MAX = 20;

const PREFIX = 'agy.';
const MAX_RECENT = 6;
const MAX_RECENT_PROXIES = 4;

export function clampChatFontSize(size: number): number {
  return Math.min(CHAT_FONT_SIZE_MAX, Math.max(CHAT_FONT_SIZE_MIN, Math.round(size)));
}

function hasKey(key: string): boolean {
  try {
    return localStorage.getItem(PREFIX + key) !== null;
  } catch {
    return false;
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
    // Storage full or unavailable.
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

export const SIDEBAR_WIDTH_DEFAULT = 300;
export const SIDEBAR_WIDTH_MIN = 240;
export const SIDEBAR_WIDTH_MAX = 440;

export function clampSidebarWidth(width: number): number {
  return Math.min(SIDEBAR_WIDTH_MAX, Math.max(SIDEBAR_WIDTH_MIN, Math.round(width)));
}

export const loadSidebarWidth = (): number =>
  clampSidebarWidth(read('sidebarWidth', isNumber, SIDEBAR_WIDTH_DEFAULT));
export const saveSidebarWidth = (width: number): void => {
  write('sidebarWidth', clampSidebarWidth(width));
};

export const loadAccountsCompact = (): boolean => read('accountsCompact', isBoolean, false);
export const saveAccountsCompact = (compact: boolean): void => {
  write('accountsCompact', compact);
};

export const loadAccountsCollapsed = (): boolean => read('accountsCollapsed', isBoolean, true);
export const saveAccountsCollapsed = (collapsed: boolean): void => {
  write('accountsCollapsed', collapsed);
};

const isUiAppearance = (value: unknown): value is UiAppearance =>
  value === 'auto' || value === 'dark' || value === 'light';

export const loadUiAppearance = (): UiAppearance =>
  read('uiAppearance', isUiAppearance, 'auto');
export const saveUiAppearance = (appearance: UiAppearance): void => {
  write('uiAppearance', appearance);
};

export const loadChatFontSize = (): number =>
  clampChatFontSize(read('chatFontSize', isNumber, CHAT_FONT_SIZE_DEFAULT));
export const saveChatFontSize = (size: number): void => {
  write('chatFontSize', clampChatFontSize(size));
};

export const loadDefaultProxy = (): string => read('defaultProxy', isString, '');

export const saveDefaultProxy = (proxy: string): void => {
  const prevDefault = loadDefaultProxy();
  write('defaultProxy', proxy);
  if (!hasKey('proxy') || read('proxy', isString, '') === prevDefault) {
    write('proxy', proxy);
  }
  if (proxy !== '') rememberRecentProxy(proxy);
};

function rememberRecentProxy(proxy: string): void {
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
  proxy: string;
  recentProxies: string[];
}

export function loadLaunch(): LaunchPrefs {
  return {
    cwd: read('cwd', isString, ''),
    recent: read('recent', isStringArray, []),
    account: read('account', isString, AUTO),
    model: read('model', isString, ''),
    proxy: hasKey('proxy') ? read('proxy', isString, '') : loadDefaultProxy(),
    recentProxies: read('recentProxies', isStringArray, []),
  };
}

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
  if (choice.proxy !== undefined) {
    write('proxy', choice.proxy);
    if (choice.proxy !== '') rememberRecentProxy(choice.proxy);
  }
}

export const loadColors = (): ColorAssignments => read('colors', isColorMap, {});
export const saveColors = (colors: ColorAssignments): void => {
  write('colors', colors);
};

export interface SavedSession {
  id: string;
  title: string;
  cwd: string;
  account: string;
  model: string;
  thoughtLevel?: string;
  permissionMode?: string;
  proxy?: string;
  conversationId: string;
  lastAccount: string;
}

const MAX_SAVED_SESSIONS = 12;

function isSavedSession(value: unknown): value is SavedSession {
  if (typeof value !== 'object' || value === null) return false;
  const item = value as Record<string, unknown>;
  return (
    isString(item.id) &&
    isString(item.title) &&
    isString(item.cwd) &&
    isString(item.account) &&
    isString(item.model) &&
    (item.thoughtLevel === undefined || isString(item.thoughtLevel)) &&
    (item.permissionMode === undefined || isString(item.permissionMode)) &&
    (item.proxy === undefined || isString(item.proxy)) &&
    isString(item.conversationId) &&
    item.conversationId !== '' &&
    isString(item.lastAccount)
  );
}

const isSavedSessionList = (value: unknown): value is SavedSession[] =>
  Array.isArray(value) && value.every(isSavedSession);

export const loadSavedSessions = (): SavedSession[] => read('sessions', isSavedSessionList, []);
export const saveSavedSessions = (sessions: readonly SavedSession[]): void => {
  write('sessions', sessions.slice(0, MAX_SAVED_SESSIONS));
};
