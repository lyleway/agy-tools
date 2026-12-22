import { describe, expect, it } from 'vitest';
import { modelOf, reportOf, totals } from '../test/usageFactory';
import { costNote, coverageNotes, emptiness, pendingNote, periodRange } from './usageNotes';

describe('emptiness', () => {
  it('says nothing while agy has been used', () => {
    expect(emptiness(reportOf())).toBeNull();
  });

  it('tells a first-time user to use agy', () => {
    const report = reportOf({ overview: { everything: totals({ requests: 0 }) } });
    expect(emptiness(report)).toEqual({
      title: '还没有用量记录',
      detail: '用 agy 聊几句之后再来看',
    });
  });

  it('says when every conversation is in a layout this version cannot read', () => {
    const report = reportOf({
      overview: { everything: totals({ requests: 0 }) },
      coverage: { databases: 3, unrecognized: 3 },
    });
    expect(emptiness(report)?.title).toBe('暂时没法统计');
    expect(emptiness(report)?.detail).toContain('请更新 agy管家');
  });

  it('does not blame the layout when only some of the conversations are unreadable', () => {
    const report = reportOf({
      overview: { everything: totals({ requests: 0 }) },
      coverage: { databases: 3, unrecognized: 2 },
    });
    expect(emptiness(report)?.title).toBe('还没有用量记录');
  });

  it('says when the only records could not be read instead of calling it a first use', () => {
    const report = reportOf({
      overview: { everything: totals({ requests: 0 }) },
      coverage: { databases: 1, damaged: 4 },
    });
    expect(emptiness(report)).toEqual({
      title: '暂时没法统计',
      detail: '有 4 条记录读不懂，没有统计在内',
    });
  });
});

describe('periodRange', () => {
  it('gives the first and the last day of a period that spans days', () => {
    expect(periodRange(reportOf({ period: '7d' }))).toBe('12-12 至 12-18');
    expect(periodRange(reportOf({ period: '30d' }))).toBe('11-19 至 12-18');
  });

  it('says nothing for today, which is one day, or for all time, which has no start', () => {
    expect(periodRange(reportOf({ period: 'today' }))).toBe('');
    expect(periodRange(reportOf({ period: 'all' }))).toBe('');
  });
});

describe('what the numbers leave out', () => {
  it('warns while conversations are not read yet, and only then', () => {
    expect(pendingNote(reportOf())).toBe('');
    expect(pendingNote(reportOf({ coverage: { pending: 2 } }))).toBe(
      '还有 2 个对话没有读完，下面的数字还不完整；过一会儿再看会更完整',
    );
  });

  it('lists what could not be read, what has no price and the prices that do not work', () => {
    const report = reportOf({
      coverage: { unrecognized: 1, damaged: 1500 },
      cost: { unpriced_requests: 1200, custom_prices_ignored: ['odd', ''] },
      models: [
        modelOf('Mystery', { id: 'mystery-1', cost: null }),
        modelOf('Unnamed', { id: '', cost: null }),
        modelOf('Priced', { id: 'priced', cost: 3 }),
      ],
    });
    expect(coverageNotes(report)).toEqual([
      '有 1 个对话的记录格式认不出来，没有统计在内',
      '有 1,500 条记录读不懂，没有统计在内',
      '有 1,200 次请求的模型没有价格，没有计入费用：mystery-1',
      '有 2 项自定价格没有生效（写法不对或数字不合理）：odd、（没有名字）',
    ]);
  });

  it('has nothing to add for a clean report', () => {
    expect(coverageNotes(reportOf())).toEqual([]);
  });
});

describe('costNote', () => {
  it('gives the estimate with what it is made of and says it is not a bill', () => {
    const note = costNote(
      reportOf({
        cost: {
          estimated: 41.2,
          cache_saved: 120,
          prices_source: 'models.dev',
          prices_date: '2026-12-01',
        },
      }),
    );
    expect(note).toEqual({
      amount: '估算费用 $41.20（缓存省下约 $120.00）',
      why: '按 models.dev 在 2026-12-01 的公开价目折算，不是账单；agy 用的是订阅额度，不会按这个数收费',
    });
  });

  it('leaves out a saving too small to name', () => {
    expect(costNote(reportOf({ cost: { estimated: 0.5, cache_saved: 0.004 } }))?.amount).toBe(
      '估算费用 $0.50',
    );
  });

  it('says so when no model has a price, and is silent when there is no cost at all', () => {
    expect(costNote(reportOf({ cost: { unpriced_requests: 4 } }))).toEqual({
      amount: '没法估算费用',
      why: '这些模型都没有价格',
    });
    expect(costNote(reportOf())).toBeNull();
  });
});
