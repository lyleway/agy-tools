import { render, screen, within } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { quotaFormula, quotaWindowValue } from '../../domain/quotaEstimates';
import { quotaEstimatesOf, reportOf } from '../../test/usageFactory';
import { QuotaEstimates } from './QuotaEstimates';

describe('the experimental quota estimate table', () => {
  it('lists each calibrated model with its weight and 5h/week/month raw estimates', () => {
    const quota = quotaEstimatesOf();
    render(<QuotaEstimates report={reportOf({ quota_estimates: quota })} />);

    expect(screen.getByRole('region', { name: '额度估算' })).toHaveTextContent('实验性 · 每账号');
    const table = screen.getByRole('table', { name: /每账号各模型/ });
    expect(within(table).getAllByRole('columnheader').map((cell) => cell.textContent)).toEqual([
      '模型',
      '权重',
      '5 小时',
      '每周',
      '每月',
    ]);
    const rows = within(table).getAllByRole('row').slice(1);
    expect(rows.map((row) => within(row).getByRole('rowheader').textContent)).toEqual([
      'Gemini 4 Neon',
      'Gemini Helium',
    ]);
    expect(rows[0]).toHaveTextContent('1.00');
    expect(rows[1]).toHaveTextContent('0.49');
    const neon = quota.models[0];
    if (neon === undefined) throw new Error('no neon estimate');
    expect(rows[0]).toHaveTextContent(quotaWindowValue(neon.windows['5h']));
    expect(rows[0]).toHaveTextContent(quotaWindowValue(neon.windows.week));
    expect(rows[0]).toHaveTextContent(quotaWindowValue(neon.windows.month));
  });

  it('explains the formula, the calibration and the uncalibrated models, and gives exact values on hover', () => {
    const quota = quotaEstimatesOf({ source: 'rolling', samples: 12, uncalibrated: ['Claude Sonnet 5.5'] });
    render(<QuotaEstimates report={reportOf({ quota_estimates: quota })} />);

    expect(screen.getByText(/非官方估算：Google AI Pro · 滚动校准 · 12 组样本/)).toBeInTheDocument();
    expect(screen.getByText(new RegExp(quotaFormula(quota).replace(/[.*+?^${}()|[\]\\]/g, '\\$&')))).toBeInTheDocument();
    expect(screen.getByText(/其他模型尚未校准：Claude Sonnet 5.5/)).toBeInTheDocument();
    const cell = screen.getAllByRole('cell').find((item) =>
      item.getAttribute('aria-label')?.startsWith('Gemini 4 Neon 5 小时'),
    );
    expect(cell).toBeDefined();
    expect(cell?.getAttribute('title')).toContain('加权额度');
    expect(cell?.getAttribute('aria-label')).toContain('约');
  });

  it('shows a dash for a model with no usage rows to derive raw tokens from and an empty state without models', () => {
    const base = quotaEstimatesOf();
    const neon = base.models[0];
    if (neon === undefined) throw new Error('no neon estimate');
    const missing = {
      ...neon,
      windows: {
        ...neon.windows,
        '5h': { ...neon.windows['5h'], raw: null, raw_low: null, raw_high: null },
      },
    };
    const { rerender } = render(
      <QuotaEstimates
        report={reportOf({ quota_estimates: quotaEstimatesOf({ models: [missing] }) })}
      />,
    );
    const cell = screen.getAllByRole('cell').find((item) =>
      item.getAttribute('aria-label')?.startsWith('Gemini 4 Neon 5 小时'),
    );
    expect(cell).toHaveClass('is-empty');
    expect(cell).toHaveTextContent('—');

    rerender(
      <QuotaEstimates report={reportOf({ quota_estimates: quotaEstimatesOf({ models: [] }) })} />,
    );
    expect(screen.getByText('还没有可估算额度的模型样本')).toBeInTheDocument();
    expect(screen.queryByRole('table', { name: /每账号各模型/ })).toBeNull();
  });
});