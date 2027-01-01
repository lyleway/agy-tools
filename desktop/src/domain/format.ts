/**
 * Turning raw values into the short Chinese phrases the interface shows.
 *
 * [INPUT] 无项目内依赖
 * [OUTPUT]
 * - parseReset / resetPassed / resetLabel / compactResetLabel / duration / compactDuration /
 *   ageLabel / fullTimeLabel: 时间文案
 * - folderName / tildePath / localPart: 路径与邮箱的展示
 * - refreshingLabel: 正在刷新哪个账号的提示
 * [POS] 文案格式化。把原始值变成界面上的中文短语：重置时间、时长、路径、账号名，以及正在刷新哪个账号。
 */

const MINUTE = 60_000;
const HOUR = 60 * MINUTE;
const DAY = 24 * HOUR;
/** The core reads reset times without a zone as Beijing time. */
const NAIVE_RESET_ZONE = '+08:00';
const NAIVE_RESET = /^(\d{4}-\d{2}-\d{2})[ T](\d{2}:\d{2})/;
const HAS_ZONE = /(Z|[+-]\d{2}:?\d{2})$/i;

/** Epoch milliseconds of a reset time as the core reports it, or null if unreadable. */
export function parseReset(reset: string): number | null {
  const text = reset.trim();
  if (text === '') return null;
  const naive = HAS_ZONE.test(text) ? null : NAIVE_RESET.exec(text);
  const parsed = Date.parse(naive ? `${naive[1]}T${naive[2]}:00${NAIVE_RESET_ZONE}` : text);
  return Number.isNaN(parsed) ? null : parsed;
}

export function resetPassed(reset: string, now: number): boolean {
  const at = parseReset(reset);
  return at !== null && at <= now;
}

interface Units {
  day: string;
  hour: string;
  minute: string;
  /** Between the two units a span shows. */
  gap: string;
}
const FULL_UNITS: Units = { day: ' 天', hour: ' 小时', minute: ' 分钟', gap: ' ' };
const COMPACT_UNITS: Units = { day: '天', hour: '时', minute: '分', gap: '' };

/** A span as its two largest units (days and hours, hours and minutes), or minutes alone. */
function span(ms: number, units: Units): string {
  if (ms >= DAY) {
    const days = Math.floor(ms / DAY);
    const hours = Math.floor((ms % DAY) / HOUR);
    return hours > 0
      ? `${days}${units.day}${units.gap}${hours}${units.hour}`
      : `${days}${units.day}`;
  }
  if (ms >= HOUR) {
    const hours = Math.floor(ms / HOUR);
    const minutes = Math.floor((ms % HOUR) / MINUTE);
    return minutes > 0
      ? `${hours}${units.hour}${units.gap}${minutes}${units.minute}`
      : `${hours}${units.hour}`;
  }
  return `${Math.max(1, Math.ceil(ms / MINUTE))}${units.minute}`;
}

export function duration(ms: number): string {
  return span(ms, FULL_UNITS);
}

/** The same span short enough for a narrow column: 2天3时, 2时17分, 45分. */
export function compactDuration(ms: number): string {
  return span(ms, COMPACT_UNITS);
}

function untilReset(reset: string, now: number, describe: (ms: number) => string): string {
  const at = parseReset(reset);
  if (at === null) return '';
  return at <= now ? '已重置' : describe(at - now);
}

export function resetLabel(reset: string, now: number): string {
  return untilReset(reset, now, (ms) => `${duration(ms)}后重置`);
}

/** How long until the reset in the short form of `compactDuration`: 2时17分后. */
export function compactResetLabel(reset: string, now: number): string {
  return untilReset(reset, now, (ms) => `${compactDuration(ms)}后`);
}

/** How long ago something happened. */
export function ageLabel(seconds: number): string {
  const minutes = Math.floor(seconds / 60);
  if (minutes < 1) return '刚刚';
  if (minutes < 60) return `${minutes} 分钟前`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `${hours} 小时前`;
  return `${Math.floor(hours / 24)} 天前`;
}

/** The exact local date and time for tooltips, `2026-12-31 16:40`. */
export function fullTimeLabel(ms: number): string {
  const date = new Date(ms);
  const pad = (value: number): string => String(value).padStart(2, '0');
  return `${String(date.getFullYear())}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

export function folderName(path: string): string {
  const parts = path.split('/').filter((part) => part !== '');
  return parts.at(-1) ?? '/';
}

export function tildePath(path: string, home: string): string {
  if (home !== '' && home !== '/' && (path === home || path.startsWith(`${home}/`))) {
    return `~${path.slice(home.length)}`;
  }
  return path;
}

export function localPart(email: string): string {
  const at = email.indexOf('@');
  return at > 0 ? email.slice(0, at) : email;
}

/** What the interface says while the quota of that one account is being refreshed. */
export function refreshingLabel(email: string): string {
  return `正在刷新 ${localPart(email)}…`;
}
