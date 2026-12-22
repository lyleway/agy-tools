/**
 * The usage report of the simulated bridge.
 *
 * [INPUT]
 * - bridge/mock-types::Answer, MockOptions (POS: 模拟桥类型)
 * - bridge/types::Bridge (POS: 后端桥接口)
 * - bridge/usage.sample.json (POS: 虚构用量样本)
 * - domain/usage::UsageReports (POS: 用量报告的数据)
 * [OUTPUT]
 * - MockUsage / createMockUsage: 模拟桥的用量统计
 * [POS] 模拟桥的用量部分。默认给出一百天虚构用量的四份报告；样本由核心的真实代码生成（见 tests/usage_sample.py），
 *       与核心的输出结构一致。
 */

import type { UsageReports } from '../domain/usage';
import type { Answer, MockOptions } from './mock-types';
import type { Bridge } from './types';
import sample from './usage.sample.json';

export type MockUsage = Pick<Bridge, 'usage'>;

/** What `agy-core stats --all-periods` writes, read once from the sample file. */
const SAMPLE_REPORTS = sample as unknown as UsageReports;

export function createMockUsage(options: MockOptions, answer: Answer): MockUsage {
  const reports = options.usage ?? SAMPLE_REPORTS;
  return { usage: () => answer(structuredClone(reports)) };
}
