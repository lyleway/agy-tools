/**
 * How the usage panel writes numbers, money and dates: the words and the rounding of the text
 * report `agy-core stats` prints (`agylib/stats_format.py`), so a number reads the same in both.
 *
 * [INPUT] 无项目内依赖
 * [OUTPUT]
 * - count / tokens / tokenParts / money / percent / seconds / speed / shortDate: 各种数字、时长与日期的写法
 * - fixed / rounded: Python 方式的定点小数与取整，也供上下文读数与终端保持同一写法
 * - share / clock: 面板自己的写法，占比（不足 1% 写成「<1%」）与钟点
 * [POS] 用量数字的写法。与终端里的用量报告同一套写法与取整，大数用「万」「亿」，同一个数在两处读起来一样。
 */

const TEN_THOUSAND = 10_000;
const HUNDRED_MILLION = 100_000_000;
const WHOLE_SECONDS_FROM = 100;
const WHOLE_SPEED_FROM = 10;
const NOTHING = '—';

/** `1234567` as `1,234,567`; the fraction, if any, is left alone. */
function grouped(text: string): string {
  const [whole = '', fraction] = text.split('.');
  const separated = whole.replace(/\B(?=(\d{3})+(?!\d))/g, ',');
  return fraction === undefined ? separated : `${separated}.${fraction}`;
}

/**
 * `value` with `digits` decimals the way Python writes it: a value exactly halfway between two
 * results goes to the even one (`toFixed` sends it up), so 1234.5 is `1234`, as in the terminal.
 * Only a binary fraction can be exactly halfway, and then `value * 2^(digits + 1)` is an odd integer.
 */
export function fixed(value: number, digits: number): string {
  const text = value.toFixed(digits);
  const halfway = value * 2 ** (digits + 1);
  if (!Number.isInteger(halfway) || halfway % 2 === 0) return text;
  const steps = Math.round(Number(text) * 10 ** digits);
  return steps % 2 === 0 ? text : ((steps - 1) / 10 ** digits).toFixed(digits);
}

/** Python's `round(value, digits)`. */
export function rounded(value: number, digits: number): number {
  return Number(fixed(value, digits));
}

function trimmed(text: string): string {
  return text.includes('.') ? text.replace(/0+$/, '').replace(/\.$/, '') : text;
}

/** A whole number as is, with thousands separated: 3,412. */
export function count(number: number): string {
  return grouped(String(number));
}

/** A token count split into the number and its unit (`万`, `亿`, or none), for a big headline. */
export function tokenParts(number: number): { value: string; unit: '' | '万' | '亿' } {
  if (number < TEN_THOUSAND) return { value: count(number), unit: '' };
  const wan = rounded(number / TEN_THOUSAND, 1);
  if (wan < TEN_THOUSAND) {
    return { value: wan >= 1000 ? grouped(fixed(wan, 0)) : trimmed(fixed(wan, 1)), unit: '万' };
  }
  return { value: trimmed(grouped(fixed(rounded(number / HUNDRED_MILLION, 2), 2))), unit: '亿' };
}

/** A token count short enough to read at a glance: 3,412 · 2,350 万 · 32.5 亿. */
export function tokens(number: number): string {
  const { value, unit } = tokenParts(number);
  return unit === '' ? value : `${value} ${unit}`;
}

export function money(dollars: number): string {
  if (dollars <= 0) return '$0';
  if (dollars < 0.005) return '<$0.01';
  return `$${grouped(fixed(dollars, dollars < TEN_THOUSAND ? 2 : 0))}`;
}

export function percent(share: number | null): string {
  return share === null ? NOTHING : `${fixed(share * 100, 0)}%`;
}

/** A wait: 4.2 秒, and whole seconds from 100 on. */
export function seconds(span: number | null): string {
  if (span === null) return NOTHING;
  const shown = rounded(span, 1);
  return `${fixed(shown, shown < WHOLE_SECONDS_FROM ? 1 : 0)} 秒`;
}

/** How fast tokens are written, without its unit: 9.5 · 84. */
export function speed(tokensPerSecond: number | null): string {
  if (tokensPerSecond === null) return NOTHING;
  const shown = rounded(tokensPerSecond, 1);
  return fixed(shown, shown < WHOLE_SPEED_FROM ? 1 : 0);
}

/** A part of the whole; a part too small to round to 1% still reads as something. */
export function share(part: number): string {
  return part > 0 && part < 0.01 ? '<1%' : percent(part);
}

// 'h23' writes just after midnight as 00:05; `hour12: false` makes some engines write 24:05.
const CLOCK = new Intl.DateTimeFormat('zh-CN', {
  hour: '2-digit',
  minute: '2-digit',
  hourCycle: 'h23',
});

/** The time of day of a moment, in the reader's own time zone: 11:10. */
export function clock(moment: number): string {
  return CLOCK.format(moment);
}

/** `2026-12-18` as `12-18`. */
export function shortDate(iso: string): string {
  return iso.slice(5);
}
