import { describe, expect, it } from 'vitest';
import { parseWeight } from './accountTraits';

describe('parseWeight', () => {
  it('reads a whole number, spaces around it ignored', () => {
    expect(parseWeight('70')).toBe(70);
    expect(parseWeight(' 5 ')).toBe(5);
    expect(parseWeight('007')).toBe(7);
  });

  it('leaves the range to the core: a number outside it is still a number', () => {
    expect(parseWeight('0')).toBe(0);
    expect(parseWeight('101')).toBe(101);
  });

  it('reads nothing from what is no whole number', () => {
    for (const typed of ['', '  ', 'heavy', '5.5', '-3', '1e2', '１２', '12 3', '1234567890']) {
      expect(parseWeight(typed), typed).toBeNull();
    }
  });
});
