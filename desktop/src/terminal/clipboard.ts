/**
 * [INPUT]
 * - platform/env::isMacOS (POS: 前端平台工具)
 * [OUTPUT]
 * - MEDIA_PASTE_KEY: 触发 agy 从剪贴板粘贴图片/视频的按键字节
 * - ClipboardDataLike: 粘贴事件里读取文件项与文本的最小剪贴板形状
 * - hasFilePaste: 粘贴事件携带文件/图片时判定为文件粘贴（交给系统剪贴板桥接）
 * - formatPastedPaths: 把拖入或复制的文件路径排成终端粘贴文本（按平台转义）
 * - encodeBase64Utf8 / decodeBase64Utf8: OSC 52 剪贴板文本的 base64 编解码
 * [POS] 终端剪贴板工具。让内嵌终端把图片/文件粘贴、拖放与 OSC 52 剪贴板读写交给 agy 和系统剪贴板，
 *       保持与原生终端的粘贴、拖放和复制行为一致。
 */

import { isMacOS } from '../platform/env';

/** Ctrl+V：agy 在 prompt 中收到它时，会自行从系统剪贴板读取图片、视频或文件。 */
export const MEDIA_PASTE_KEY = '\x16';

export interface ClipboardDataLike {
  items: ArrayLike<{ kind: string }>;
  files?: ArrayLike<unknown>;
  getData: (type: string) => string;
}

/** True when a paste carries files or images, which agy attaches instead of inserting as text. */
export function hasFilePaste(data: ClipboardDataLike | null): boolean {
  if (!data) return false;
  for (let index = 0; index < data.items.length; index += 1) {
    if (data.items[index]?.kind === 'file') return true;
  }
  return (data.files?.length ?? 0) > 0;
}

const MAC_SHELL_SPECIAL = /[\s\\'"(){}[\]$&;|<>*?!`]/g;

function escapeMacPath(path: string): string {
  return path.replace(MAC_SHELL_SPECIAL, '\\$&');
}

function quoteWindowsPath(path: string): string {
  return /[\s"&()<>^|]/.test(path) ? `"${path}"` : path;
}

/** File paths as terminal paste text: each path quoted for the platform's shell and file drops. */
export function formatPastedPaths(paths: readonly string[], mac: boolean = isMacOS()): string {
  return paths
    .filter((path) => path !== '')
    .map((path) => (mac ? escapeMacPath(path) : quoteWindowsPath(path)))
    .join(' ');
}

/** UTF-8 text as base64 for an OSC 52 clipboard write. */
export function encodeBase64Utf8(text: string): string {
  const bytes = new TextEncoder().encode(text);
  let binary = '';
  for (const byte of bytes) binary += String.fromCharCode(byte);
  return btoa(binary);
}

/** Base64 from an OSC 52 clipboard payload back to UTF-8 text; null when malformed. */
export function decodeBase64Utf8(encoded: string): string | null {
  if (!/^[A-Za-z0-9+/]*={0,2}$/.test(encoded)) return null;
  const padded = encoded.padEnd(Math.ceil(encoded.length / 4) * 4, '=');
  try {
    const binary = atob(padded);
    const bytes = Uint8Array.from(binary, (char) => char.charCodeAt(0));
    return new TextDecoder().decode(bytes);
  } catch {
    return null;
  }
}
