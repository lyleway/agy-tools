import { describe, expect, it } from 'vitest';
import { tierMark } from './tier';

describe('tierMark', () => {
  it('returns null when tier is absent or blank', () => {
    expect(tierMark(undefined)).toBeNull();
    expect(tierMark({ id: '', name: '' })).toBeNull();
  });

  it('classifies Ultra, Pro, and Free tiers', () => {
    expect(tierMark({ id: 'g1-ultra-tier', name: 'Google AI Ultra' })).toEqual({
      kind: 'ultra',
      label: 'Ultra',
    });
    expect(tierMark({ id: 'g1-pro-tier', name: 'Google AI Pro' })).toEqual({
      kind: 'pro',
      label: 'Pro',
    });
    expect(tierMark({ id: 'free-tier', name: 'Antigravity' })).toEqual({
      kind: 'free',
      label: 'Free',
    });
  });

  it('classifies the free plan by the name agy reports for it, with no id', () => {
    expect(tierMark({ id: '', name: 'Antigravity Starter Quota' })).toEqual({
      kind: 'free',
      label: 'Free',
    });
  });

  it('classifies Plus as a tier of its own, whether agy reports its name, its id, or both', () => {
    const plus = { kind: 'plus', label: 'Plus' };
    // The status line reports the plan name only, so a live-sourced tier has no id.
    expect(tierMark({ id: '', name: 'Google AI Plus' })).toEqual(plus);
    expect(tierMark({ id: 'g1-plus-tier', name: '' })).toEqual(plus);
    expect(tierMark({ id: 'g1-plus-tier', name: 'Google AI Plus' })).toEqual(plus);
  });
});
