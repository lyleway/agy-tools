import { describe, expect, it } from 'vitest';
import { dayNumber, isoOf, mondayOf, weekdayOf } from './calendar';

describe('calendar days', () => {
  it('counts days from 1970-01-01 and writes them back', () => {
    expect(dayNumber('1970-01-01')).toBe(0);
    expect(dayNumber('2026-12-18')).toBe(20805);
    expect(isoOf(20805)).toBe('2026-12-18');
    expect(isoOf(dayNumber('2028-02-29'))).toBe('2028-02-29');
  });

  it('steps over the end of a month and of a year as one day', () => {
    expect(dayNumber('2027-01-01') - dayNumber('2026-12-31')).toBe(1);
    expect(dayNumber('2028-03-01') - dayNumber('2028-02-28')).toBe(2);
    expect(isoOf(dayNumber('2026-12-31') + 1)).toBe('2027-01-01');
  });

  it('knows the weekday, Monday being 0', () => {
    expect(weekdayOf(dayNumber('2026-12-14'))).toBe(0);
    expect(weekdayOf(dayNumber('2026-12-18'))).toBe(4);
    expect(weekdayOf(dayNumber('2026-12-20'))).toBe(6);
    expect(weekdayOf(dayNumber('1970-01-01'))).toBe(3);
  });

  it('finds the Monday of a week, Sunday still belonging to the week before the next Monday', () => {
    expect(isoOf(mondayOf(dayNumber('2026-12-14')))).toBe('2026-12-14');
    expect(isoOf(mondayOf(dayNumber('2026-12-18')))).toBe('2026-12-14');
    expect(isoOf(mondayOf(dayNumber('2026-12-20')))).toBe('2026-12-14');
    expect(isoOf(mondayOf(dayNumber('2026-12-21')))).toBe('2026-12-21');
  });

  it('does not depend on the zone the test runs in', () => {
    const before = process.env.TZ;
    try {
      for (const zone of ['Pacific/Kiritimati', 'Pacific/Pago_Pago', 'UTC']) {
        process.env.TZ = zone;
        expect(isoOf(dayNumber('2026-12-18'))).toBe('2026-12-18');
        expect(weekdayOf(dayNumber('2026-12-18'))).toBe(4);
      }
    } finally {
      if (before === undefined) delete process.env.TZ;
      else process.env.TZ = before;
    }
  });
});
