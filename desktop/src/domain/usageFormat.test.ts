import { describe, expect, it } from 'vitest';
import {
  clock,
  count,
  money,
  percent,
  seconds,
  share,
  shortDate,
  speed,
  tokenParts,
  tokens,
} from './usageFormat';
import cases from './usageFormat.cases.json';

describe('tokens', () => {
  it('writes small counts whole', () => {
    for (const [number, text] of [
      [0, '0'],
      [999, '999'],
      [3412, '3,412'],
      [9999, '9,999'],
    ] as const) {
      expect(tokens(number)).toBe(text);
    }
  });

  it('names ten thousands and hundred millions', () => {
    for (const [number, text] of [
      [10_000, '1 万'],
      [123_456, '12.3 万'],
      [2_350_000, '235 万'],
      [12_345_678, '1,235 万'],
      [100_000_000, '1 亿'],
      [325_000_000, '3.25 亿'],
      [3_250_000_000, '32.5 亿'],
      [123_456_789_012, '1,234.57 亿'],
    ] as const) {
      expect(tokens(number)).toBe(text);
    }
  });

  it('does not write a number just short of a hundred million as ten thousand ten thousands', () => {
    expect(tokens(99_999_999)).toBe('1 亿');
  });

  it('rounds a half to the even digit, as the terminal does', () => {
    expect(tokens(12_500)).toBe('1.2 万');
    expect(tokens(37_500)).toBe('3.8 万');
    expect(tokens(12_344_500)).toBe('1,234 万');
    expect(tokens(112_500_000)).toBe('1.12 亿');
  });

  it('splits the number from its unit for a headline', () => {
    expect(tokenParts(3412)).toEqual({ value: '3,412', unit: '' });
    expect(tokenParts(404_000_000)).toEqual({ value: '4.04', unit: '亿' });
    expect(tokenParts(12_345_678)).toEqual({ value: '1,235', unit: '万' });
  });
});

describe('the other formats', () => {
  it('shows cents until the sum is large and says so below a cent', () => {
    expect(money(0.42)).toBe('$0.42');
    expect(money(12.5)).toBe('$12.50');
    expect(money(1234.5)).toBe('$1,234.50');
    expect(money(12_345.6)).toBe('$12,346');
    expect(money(0.004)).toBe('<$0.01');
    expect(money(0.005)).toBe('$0.01');
    expect(money(0)).toBe('$0');
  });

  it('gives a wait a decimal until it is long', () => {
    expect(seconds(0.04)).toBe('0.0 秒');
    expect(seconds(4.2)).toBe('4.2 秒');
    expect(seconds(99.94)).toBe('99.9 秒');
    expect(seconds(99.96)).toBe('100 秒');
    expect(seconds(100.4)).toBe('100 秒');
  });

  it('gives a speed a decimal until it is ten', () => {
    expect(speed(0)).toBe('0.0');
    expect(speed(9.54)).toBe('9.5');
    expect(speed(9.96)).toBe('10');
    expect(speed(84.4)).toBe('84');
    expect(speed(1234.6)).toBe('1235');
  });

  it('writes what was never timed as a dash', () => {
    expect([seconds(null), speed(null), percent(null)]).toEqual(['—', '—', '—']);
  });

  it('writes a share as a whole percent and a count with thousands apart', () => {
    expect(percent(0.974)).toBe('97%');
    expect(percent(1)).toBe('100%');
    expect(count(12_425)).toBe('12,425');
  });

  it('writes a date as month and day', () => {
    expect(shortDate('2026-01-05')).toBe('01-05');
    expect(shortDate('2026-12-18')).toBe('12-18');
  });
});

describe('share', () => {
  it('writes a part as a percentage', () => {
    expect(share(0.52)).toBe('52%');
    expect(share(1)).toBe('100%');
    expect(share(0.01)).toBe('1%');
  });

  it('keeps a tiny part visible instead of rounding it away', () => {
    expect(share(0.0049)).toBe('<1%');
    expect(share(0.0099)).toBe('<1%');
  });

  it('writes nothing as nothing', () => {
    expect(share(0)).toBe('0%');
  });
});

describe('clock', () => {
  it('writes the hour and minute of a moment with two digits each', () => {
    expect(clock(new Date('2026-12-18T11:10:00').getTime())).toBe('11:10');
    expect(clock(new Date('2026-12-18T09:05:59').getTime())).toBe('09:05');
  });

  it('writes the first minutes of the day as 00, never 24', () => {
    expect(clock(new Date('2026-12-18T00:05:00').getTime())).toBe('00:05');
  });
});

describe('the terminal report writes the same', () => {
  // The cases are what `agylib/stats_format.py` writes for borders, halves and random sizes.
  const formats = { count, tokens, money, percent, seconds, speed };
  type Name = keyof typeof formats;
  const written = cases as unknown as Record<Name, [number | null, string][]>;
  const pairs = (Object.keys(formats) as Name[]).flatMap((name) =>
    written[name].map(([input, text]) => ({ name, input, text })),
  );

  it('has cases for every format', () => {
    expect(Object.keys(cases).sort()).toEqual(Object.keys(formats).sort());
    expect(pairs.length).toBeGreaterThan(300);
  });

  it.each(pairs)('$name($input) is $text', ({ name, input, text }) => {
    const write = formats[name] as (value: number | null) => string;
    expect(write(input)).toBe(text);
  });
});
