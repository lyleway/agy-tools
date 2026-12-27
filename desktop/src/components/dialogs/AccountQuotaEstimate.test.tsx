import { within } from '@testing-library/react';
import { beforeEach, describe, expect, it } from 'vitest';
import { sampleSnapshot } from '../../bridge/mock-data';
import { quotaWindowValue } from '../../domain/quotaEstimates';
import { card, openDialog } from '../../test/accountsDialog';
import { resetApp } from '../../test/harness';

beforeEach(() => {
  resetApp();
});

describe('the experimental quota estimate on an account card', () => {
  it('shows the calibrated models and their windows for a Pro account only', async () => {
    const snapshot = sampleSnapshot();
    const quota = snapshot.quota_estimates;
    if (quota === undefined) throw new Error('sample snapshot has no quota estimate');
    await openDialog(snapshot);

    const section = within(card('bob.work@gmail.com')).getByRole('region', {
      name: 'bob.work 的额度估算',
    });
    expect(within(section).getByText('实验性额度估算')).toBeInTheDocument();
    expect(within(section).getByText('每账号 · Google AI Pro')).toBeInTheDocument();
    expect(within(section).getByText('非官方')).toBeInTheDocument();
    for (const model of quota.models) {
      expect(within(section).getByText(model.label.replace('Gemini 4 ', 'Gemini '))).toBeInTheDocument();
      for (const window of ['5h', 'week', 'month'] as const) {
        expect(
          within(section).getAllByText(quotaWindowValue(model.windows[window])).length,
        ).toBeGreaterThan(0);
      }
    }
    const neon = within(section)
      .getByText('Gemini Neon')
      .closest('.account-quota-estimate__model');
    expect(neon?.getAttribute('title')).toContain('每 token 权重 1.00');
    expect(neon?.getAttribute('title')).toContain('加权额度');
    expect(neon?.getAttribute('title')).toContain('非官方实验性估算');

    expect(within(card('alice@gmail.com')).queryByRole('region', { name: /额度估算/ })).toBeNull();
    expect(within(card('carol@gmail.com')).queryByRole('region', { name: /额度估算/ })).toBeNull();
    expect(
      within(card('dave@gmail.com')).getByRole('region', { name: 'dave 的额度估算' }),
    ).toBeInTheDocument();
  });

  it('stays out of the card when the snapshot has no estimate', async () => {
    const snapshot = sampleSnapshot();
    delete snapshot.quota_estimates;
    await openDialog(snapshot);
    expect(
      within(card('bob.work@gmail.com')).queryByRole('region', { name: /额度估算/ }),
    ).toBeNull();
  });

  it('stays out of the card when no model has a usage sample to derive raw tokens from', async () => {
    const snapshot = sampleSnapshot();
    const quota = snapshot.quota_estimates;
    if (quota === undefined) throw new Error('sample snapshot has no quota estimate');
    snapshot.quota_estimates = {
      ...quota,
      models: quota.models.map((model) => ({
        ...model,
        windows: {
          '5h': { ...model.windows['5h'], raw: null, raw_low: null, raw_high: null },
          week: { ...model.windows.week, raw: null, raw_low: null, raw_high: null },
          month: { ...model.windows.month, raw: null, raw_low: null, raw_high: null },
        },
      })),
    };
    await openDialog(snapshot);
    expect(
      within(card('bob.work@gmail.com')).queryByRole('region', { name: /额度估算/ }),
    ).toBeNull();
  });
});