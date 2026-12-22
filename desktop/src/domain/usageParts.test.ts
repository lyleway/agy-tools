import { describe, expect, it } from 'vitest';
import { totals } from '../test/usageFactory';
import { partsOf } from './usageParts';

describe('partsOf', () => {
  it('names the three parts in the order they are drawn', () => {
    const parts = partsOf(totals({ input: 2_000_000, output: 300_000, cache_read: 9_000_000 }));

    expect(parts.map((part) => [part.key, part.name, part.tokens])).toEqual([
      ['fresh', '新读入', 2_000_000],
      ['made', '生成', 300_000],
      ['cached', '复用缓存', 9_000_000],
    ]);
  });

  it('adds up to the total of the period', () => {
    const usage = totals({ input: 12, output: 34, cache_read: 56 });

    const sum = partsOf(usage).reduce((all, part) => all + part.tokens, 0);

    expect(sum).toBe(usage.tokens);
  });

  it('says what the thinking was inside what was written, when there was any', () => {
    const [, made] = partsOf(totals({ output: 500_000, thinking: 120_000 }));

    expect(made?.hint).toBe('模型写出来的内容，其中思考过程 12 万');
  });

  it('leaves the thinking out of the explanation when there was none', () => {
    const [, made] = partsOf(totals({ output: 500_000, thinking: 0 }));

    expect(made?.hint).toBe('模型写出来的内容');
  });
});
