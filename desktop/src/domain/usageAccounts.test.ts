import { describe, expect, it } from 'vitest';
import { account } from '../bridge/mock-data';
import type { UsageAccountWindowTotals } from './usage';
import {
  ACCOUNT_WINDOW_HELP,
  UNATTRIBUTED_LABEL,
  accountLabel,
  accountTitle,
  windowDetail,
  windowExact,
  windowValue,
} from './usageAccounts';
import { accountWindowOf } from '../test/usageFactory';

describe('reading an account row', () => {
  const accounts = [
    account('alice@example.com', { alias: 'work' }),
    account('bob@example.com'),
  ];

  it('names an account by its alias, else its local part, and keeps the full e-mail in the title', () => {
    expect(accountLabel('alice@example.com', accounts)).toBe('work');
    expect(accountTitle('alice@example.com', accounts)).toBe('work · alice@example.com');
    expect(accountLabel('bob@example.com', accounts)).toBe('bob');
    expect(accountTitle('bob@example.com', accounts)).toBe('bob · bob@example.com');
    expect(accountLabel('gone@example.com', accounts)).toBe('gone');
  });

  it('names the unattributed record and explains what it is', () => {
    expect(accountLabel('', accounts)).toBe(UNATTRIBUTED_LABEL);
    expect(accountTitle('', accounts)).toContain('无法归属');
  });

  it('writes a short window value, a dash when unused, and exact numbers for hover and screen readers', () => {
    const empty = accountWindowOf({ requests: 0, input: 0 });
    expect(windowValue(empty)).toBe('—');
    expect(windowExact(empty)).toBe('没有用量');
    expect(windowDetail(empty)).toBe('没有用量');

    const used = accountWindowOf({
      requests: 10,
      input: 1_000_000,
      output: 0,
      cache_read: 9_000_000,
      thinking: 0,
      cache_hit: 0.9,
      first_text_wait_seconds: 4.2,
      tokens_per_second: 65,
      cost: 1.25,
    });
    expect(windowValue(used)).toBe('1,000 万');
    expect(windowExact(used)).toBe('10,000,000 tokens');
    expect(windowDetail(used)).toBe(
      '10,000,000 tokens · 10 次请求 · 命中缓存 90% · 平均响应 4.2 秒 · 生成速度 65 tokens/秒 · 估算 $1.25',
    );
  });

  it('leaves out what was never measured and a zero cost', () => {
    const window: UsageAccountWindowTotals = accountWindowOf({
      requests: 2,
      input: 30,
      output: 0,
      cache_read: 0,
      cache_hit: null,
      first_text_wait_seconds: null,
      tokens_per_second: null,
      cost: 0,
    });
    expect(windowDetail(window)).toBe('30 tokens · 2 次请求');
  });

  it('says what the five-hour window means so it is not mistaken for a quota cycle', () => {
    expect(ACCOUNT_WINDOW_HELP['5h']).toContain('不是额度重置周期');
  });
});
