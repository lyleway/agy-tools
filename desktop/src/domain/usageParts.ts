/**
 * What a period's tokens are made of, as the three parts the panel draws and names.
 *
 * [INPUT]
 * - domain/usage::UsageTotals (POS: 用量报告的数据)
 * - domain/usageFormat::tokens (POS: 用量数字的写法)
 * [OUTPUT]
 * - PartKey / UsagePart: 一部分及其说明
 * - partsOf: 新读入、生成、复用缓存三部分
 * [POS] 用量的构成。三部分加起来正好是总量；叫法是日常的话（新读入 / 生成 / 复用缓存），悬停时再解释。
 */

import type { UsageTotals } from './usage';
import { tokens } from './usageFormat';

export type PartKey = 'fresh' | 'made' | 'cached';

export interface UsagePart {
  key: PartKey;
  name: string;
  tokens: number;
  /** What a hover explains. */
  hint: string;
}

/** The three parts, in the order they are drawn; their tokens add up to `usage.tokens`. */
export function partsOf(usage: UsageTotals): UsagePart[] {
  const thought = usage.thinking > 0 ? `，其中思考过程 ${tokens(usage.thinking)}` : '';
  return [
    {
      key: 'fresh',
      name: '新读入',
      tokens: usage.input,
      hint: '重新读进模型的内容，没有命中缓存',
    },
    { key: 'made', name: '生成', tokens: usage.output, hint: `模型写出来的内容${thought}` },
    {
      key: 'cached',
      name: '复用缓存',
      tokens: usage.cache_read,
      hint: '命中缓存、不用重新读取的内容',
    },
  ];
}
