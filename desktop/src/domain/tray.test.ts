import { describe, expect, it } from 'vitest';
import { account, quotaOf, sampleSnapshot } from '../bridge/mock-data';
import { traySummary } from './tray';
import type { Quota } from './types';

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

  it('orders the lines by weekly reset time when that order is chosen', () => {
    const at = (hours: number) => new Date(NOW + hours * 3_600_000).toISOString();
    const withWeeklyReset = (email: string, reset: string) =>
      account(email, {
        quota: {
          state: 'ok',
          buckets: {
            gw: { pct: 80, reset },
            g5: { pct: 80, reset: at(1) },
            cw: { pct: 80, reset },
            c5: { pct: 80, reset: at(1) },
          },
        },
      });
    const snapshot = {
      slot_email: null,
      accounts: [
        account('no-reset@x.com', { quota: { state: 'ok', buckets: {} } }),
        withWeeklyReset('later@x.com', at(72)),
        withWeeklyReset('soon@x.com', at(2)),
      ],
    };

    expect(traySummary(snapshot, NOW, undefined, 'weekly').lines).toEqual([
      '○ soon@x.com · G 80% · C 80%',
      '○ later@x.com · G 80% · C 80%',
      '○ no-reset@x.com · G — · C —',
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

  it('adds the renewal reminder label to an account due tomorrow, today or already overdue', () => {
    const now = new Date(2027, 0, 1, 12, 0).getTime();
    const quota: Quota = {
      state: 'ok',
      checked_at: now / 1000,
      buckets: {
        gw: { pct: 80, reset: '2099-01-01T00:00:00Z' },
        g5: { pct: 80, reset: '2099-01-01T00:00:00Z' },
        cw: { pct: 80, reset: '2099-01-01T00:00:00Z' },
        c5: { pct: 80, reset: '2099-01-01T00:00:00Z' },
      },
    };
    const withDue = (email: string, next_payment: string) =>
      account(email, {
        quota,
        subscription: {
          plan: 'Google AI Pro (5 TB)',
          price: '¥720',
          period: 'month',
          next_payment,
          payment_card: '',
        },
      });
    const lines = traySummary(
      {
        slot_email: null,
        accounts: [
          withDue('bob@x.com', '2027-01-02'),
          withDue('carol@x.com', '2027-01-01'),
          withDue('dave@x.com', '2026-12-30'),
          withDue('erin@x.com', '2027-01-03'),
        ],
      },
      now,
    ).lines;

    expect(lines.find((line) => line.includes('bob@x.com'))).toBe(
      '○ bob@x.com · G 80% · C 80% · 明天续费',
    );
    expect(lines.find((line) => line.includes('carol@x.com'))).toBe(
      '○ carol@x.com · G 80% · C 80% · 今天续费',
    );
    expect(lines.find((line) => line.includes('dave@x.com'))).toBe(
      '○ dave@x.com · G 80% · C 80% · 续费已过 2 天',
    );
    expect(lines.find((line) => line.includes('erin@x.com'))).toBe(
      '○ erin@x.com · G 80% · C 80%',
    );
  });

  it('handles signed-out slot, empty account list, and optional update label', () => {
    expect(traySummary({ slot_email: null, accounts: [] }, NOW, '1.1.0')).toEqual({
      slot_label: '当前槽位：未登录',
      lines: [],
      update_label: '发现新版本 v1.1.0',
    });
  });
});
