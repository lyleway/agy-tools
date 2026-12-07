/**
 * [INPUT] 无项目内依赖
 * [OUTPUT]
 * - TERMINAL_FONT / TERMINAL_LINE_HEIGHT: 终端字体栈与行高
 * - TERMINAL_FONT_SIZE / TERMINAL_FONT_SIZE_MIN / TERMINAL_FONT_SIZE_MAX / clampTerminalFontSize:
 *   默认字号、字号范围与夹取
 * - TERMINAL_THEME / TERMINAL_LIGHT_THEME: 深色与浅色配色
 * - TerminalAppearance / resolveTerminalTheme / systemPrefersDark: 外观选项（跟随系统、深色、浅色）；
 *   按外观与系统偏好选配色；系统是否偏好深色
 * [POS] 终端外观。终端的字体、行高、字号范围与深浅双色配色方案。
 */

import type { ITheme } from '@xterm/xterm';

export type TerminalAppearance = 'auto' | 'dark' | 'light';

export const TERMINAL_FONT =
  '"SF Mono", "Cascadia Mono", "JetBrains Mono", Menlo, Monaco, Consolas, "PingFang SC", "Microsoft YaHei", monospace';
export const TERMINAL_FONT_SIZE = 13;
export const TERMINAL_FONT_SIZE_MIN = 11;
export const TERMINAL_FONT_SIZE_MAX = 20;
export const TERMINAL_LINE_HEIGHT = 1.32;

export function clampTerminalFontSize(size: number): number {
  return Math.min(TERMINAL_FONT_SIZE_MAX, Math.max(TERMINAL_FONT_SIZE_MIN, Math.round(size)));
}

export const TERMINAL_THEME: ITheme = {
  background: '#13141b',
  foreground: '#e1e3ee',
  cursor: '#b7a4fb',
  cursorAccent: '#13141b',
  selectionBackground: 'rgba(167, 139, 250, 0.34)',
  black: '#2a2c3a',
  red: '#f7768e',
  green: '#9ece6a',
  yellow: '#e0af68',
  blue: '#7aa2f7',
  magenta: '#bb9af7',
  cyan: '#7dcfff',
  white: '#c9cce0',
  brightBlack: '#767b96',
  brightRed: '#ff8fa3',
  brightGreen: '#b2e07e',
  brightYellow: '#f0c47c',
  brightBlue: '#8fb4ff',
  brightMagenta: '#cbacff',
  brightCyan: '#94daff',
  brightWhite: '#f3f4fa',
};

export const TERMINAL_LIGHT_THEME: ITheme = {
  background: '#fafbfe',
  foreground: '#1e2030',
  cursor: '#6a59e6',
  cursorAccent: '#fafbfe',
  selectionBackground: 'rgba(106, 89, 230, 0.22)',
  black: '#2b2e42',
  red: '#cf222e',
  green: '#1a7f37',
  yellow: '#9a6700',
  blue: '#0969da',
  magenta: '#8250df',
  cyan: '#057a99',
  white: '#57606a',
  brightBlack: '#6e7781',
  brightRed: '#e12d39',
  brightGreen: '#2da44e',
  brightYellow: '#bf8700',
  brightBlue: '#218bff',
  brightMagenta: '#a475f9',
  brightCyan: '#1b9aaa',
  brightWhite: '#1f2328',
};

export function systemPrefersDark(): boolean {
  if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') return true;
  const light = window.matchMedia('(prefers-color-scheme: light)').matches;
  const dark = window.matchMedia('(prefers-color-scheme: dark)').matches;
  return dark || !light;
}

export function resolveTerminalTheme(
  appearance: TerminalAppearance,
  prefersDark: boolean,
): { theme: ITheme; isDark: boolean } {
  const isDark = appearance === 'auto' ? prefersDark : appearance === 'dark';
  return { theme: isDark ? TERMINAL_THEME : TERMINAL_LIGHT_THEME, isDark };
}
