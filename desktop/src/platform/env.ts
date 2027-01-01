/**
 * Cross-platform keyboard modifier & OS helper.
 *
 * [INPUT] 无项目内依赖
 * [OUTPUT]
 * - ModifierKeyState: 主修饰键状态
 * - isMacOS / isPrimaryMod / modShortcut: 跨平台主修饰键判定与快捷键标签生成
 * [POS] 前端平台工具。统一识别 macOS (`⌘`) 与 Windows (`Ctrl+`)，避免组件硬编码修饰键。
 */

export function isMacOS(platform = typeof navigator === 'undefined' ? '' : navigator.platform): boolean {
  return /mac/i.test(platform);
}

export interface ModifierKeyState {
  metaKey: boolean;
  ctrlKey: boolean;
  altKey: boolean;
}

/** True when the platform primary shortcut key is held without unintended modifiers. */
export function isPrimaryMod(event: ModifierKeyState, mac = isMacOS()): boolean {
  if (event.altKey) return false;
  return mac ? event.metaKey && !event.ctrlKey : event.ctrlKey && !event.metaKey;
}

export function modShortcut(key: string, mac = isMacOS()): string {
  return mac ? `⌘${key}` : `Ctrl+${key}`;
}
