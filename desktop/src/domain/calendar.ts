/**
 * Calendar days as whole numbers, so a window of days never depends on the browser's time zone.
 *
 * [INPUT] 无项目内依赖
 * [OUTPUT]
 * - dayNumber / isoOf: `YYYY-MM-DD` 与「自 1970-01-01 起的第几天」互转
 * - mondayOf: 某天所在那周的周一
 * - weekdayOf: 某天是周几（周一为 0）
 * [POS] 日历日期。核心报告里的日期是核心所在机器的日历日；把它们当整数天来算，按周、按窗口切分时
 *       不受浏览器时区与夏令时影响。
 */

const DAY_MS = 86_400_000;
/** 1970-01-01 was a Thursday: three days after a Monday. */
const EPOCH_WEEKDAY = 3;

/** The day `YYYY-MM-DD` as days since 1970-01-01. */
export function dayNumber(iso: string): number {
  return Date.parse(`${iso}T00:00:00Z`) / DAY_MS;
}

/** The day that many days since 1970-01-01, as `YYYY-MM-DD`. */
export function isoOf(day: number): string {
  return new Date(day * DAY_MS).toISOString().slice(0, 10);
}

/** 0 for Monday up to 6 for Sunday. */
export function weekdayOf(day: number): number {
  return (((day + EPOCH_WEEKDAY) % 7) + 7) % 7;
}

/** The Monday of the week the day belongs to (weeks run Monday to Sunday). */
export function mondayOf(day: number): number {
  return day - weekdayOf(day);
}
