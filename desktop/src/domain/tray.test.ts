import { describe, expect, it } from 'vitest';
import { account, quotaOf, sampleSnapshot } from '../bridge/mock-data';
import { traySummary } from './tray';

const NOW = Date.parse('2026-11-18T00:00:00Z');

describe('traySummary', () => {
  it('formats active slot, tiers, quotas, and unavailable accounts', () => {
    const snapshot = sampleSnapshot();
    snapshot.accounts.push(account('erin@gmail.com', { quota: { state: 'unsupported_region' } }));

    const summary = traySummary(snapshot, NOW);

    expect(summary.slot_label).toBe('当前槽位：alice@gmail.com (Ultra)');
    expect(summary.lines).toEqual([
      '● alice@gmail.com (Ultra) · G 78% · C 100%',
      '○ bob.work@gmail.com (Pro) · G 12% · C 54%',
      '○ carol@gmail.com (Free) · G 100% · C 8%',
      '× dave@gmail.com (Pro) · 需要重新登录',
      '× erin@gmail.com · 地区受限',
    ]);
  });

  it('lists the accounts with quota first and keeps the slot marker on the slot account', () => {
    const snapshot = sampleSnapshot();
    const [alice, bob, carol, dave] = snapshot.accounts;
    if (!alice || !bob || !carol || !dave) throw new Error('missing sample accounts');
    snapshot.accounts = [
      { ...alice, quota: quotaOf({ gw: 0, g5: 0, cw: 0, c5: 0 }) },
      dave,
      carol,
      bob,
    ];

    expect(traySummary(snapshot, NOW).lines).toEqual([
      '○ carol@gmail.com (Free) · G 100% · C 8%',
      '○ bob.work@gmail.com (Pro) · G 12% · C 54%',
      '● alice@gmail.com (Ultra) · G 0% · C 0%',
      '× dave@gmail.com (Pro) · 需要重新登录',
    ]);
  });

  it('reads an account whose plan lists only the weekly window by that window', () => {
    const weeklyOnly = account('starter@gmail.com', {
      quota: { state: 'ok', buckets: { gw: { pct: 99, reset: '2026-11-25T00:00:00Z' } } },
    });

    expect(traySummary({ slot_email: null, accounts: [weeklyOnly] }, NOW).lines).toEqual([
      '○ starter@gmail.com · G 99% · C —',
    ]);
  });

  it('handles signed-out slot, empty account list, and optional update label', () => {
    expect(traySummary({ slot_email: null, accounts: [] }, NOW, '1.1.0')).toEqual({
      slot_label: '当前槽位：未登录',
      lines: [],
      update_label: '发现新版本 v1.1.0',
    });
  });
});
