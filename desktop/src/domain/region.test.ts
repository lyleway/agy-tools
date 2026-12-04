import { describe, expect, it } from 'vitest';
import { account } from '../bridge/mock-data';
import { countryPageUrl, regionOf } from './region';
import type { Quota } from './types';

describe('regionOf', () => {
  const regionWhen = (state: Quota['state']) => regionOf(account('a', { quota: { state } }));

  it('takes Google’s verdict from the quota answer', () => {
    expect(regionWhen('ok')).toBe('supported');
    expect(regionWhen('unsupported_region')).toBe('restricted');
  });

  it('claims nothing when the answer is about something else', () => {
    const others = ['unknown', 'ineligible', 'no_keychain', 'auth_failed', 'timeout', 'error', 'parse_err'] as const;
    for (const state of others) expect(regionWhen(state), state).toBe('unknown');
  });
});

describe('countryPageUrl', () => {
  it('opens Google’s country page for the account, with the address escaped', () => {
    const url = new URL(countryPageUrl('a+b@gmail.com'));

    expect(`${url.origin}${url.pathname}`).toBe('https://policies.google.com/country-association-form');
    expect(url.searchParams.get('authuser')).toBe('a+b@gmail.com');
  });
});
