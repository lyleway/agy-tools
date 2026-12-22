import { describe, expect, it } from 'vitest';
import { USAGE_PERIODS } from '../domain/usage';
import type { UsagePeriod, UsageReport } from '../domain/usage';
import { reportsOf } from '../test/usageFactory';
import { createMockUsage } from './mock-usage';
import sample from './usage.sample.json';

const now = <T>(value: T): Promise<T> => Promise.resolve(value);

/** A report as the sample file types it, where the period is a plain string. */
type SampleReport = Omit<UsageReport, 'period'> & { period: string };

describe('the sample file', () => {
  // The assignment is the check: the file is written by the core, so a field the panel reads
  // and the core stopped writing (or renamed) makes the project fail to compile.
  it('has every field the panel reads, in every period', () => {
    const reports: Record<UsagePeriod, SampleReport> = sample;
    expect(Object.keys(reports)).toEqual([...USAGE_PERIODS]);
  });
});

describe('the simulated usage report', () => {
  it('gives every period of a hundred days of made-up use unless told otherwise', async () => {
    const reports = await createMockUsage({}, now).usage();
    expect(Object.keys(reports)).toEqual([...USAGE_PERIODS]);
    for (const period of USAGE_PERIODS) {
      expect(reports[period].period).toBe(period);
      expect(reports[period].usage.requests).toBeGreaterThan(0);
    }
    expect(reports.all.usage.requests).toBeGreaterThan(reports['7d'].usage.requests);
  });

  it('gives the reports it was set up with, as a copy that cannot spoil the next answer', async () => {
    const set = reportsOf({ usage: { requests: 3 } });
    const mock = createMockUsage({ usage: set }, now);
    const first = await mock.usage();
    expect(first).toEqual(set);
    first.all.usage.requests = 99;
    expect((await mock.usage()).all.usage.requests).toBe(3);
  });
});
