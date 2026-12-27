import { describe, expect, it } from 'vitest';
import {
  EMPTY_SUBSCRIPTION,
  SUBSCRIPTION_LIMITS,
  daysUntilPayment,
  hasSubscription,
  paymentDue,
  priceLabel,
  renewalReminder,
  sameSubscription,
  subscriptionProblem,
  subscriptionSummary,
  trimSubscription,
} from './subscription';
import type { AccountSubscription } from './types';

const NOW = new Date(2027, 0, 1, 15, 30).getTime();

const filled = (changes: Partial<AccountSubscription> = {}): AccountSubscription => ({
  plan: 'Google AI Pro (5 TB)',
  price: '¥720',
  period: 'month',
  next_payment: '2027-01-08',
  payment_card: '招商银行 Visa 尾号 1234',
  ...changes,
});

describe('recognising and tidying subscription details', () => {
  it('counts an absent or all-blank record as not filled in', () => {
    expect(hasSubscription(undefined)).toBe(false);
    expect(hasSubscription(EMPTY_SUBSCRIPTION)).toBe(false);
    expect(hasSubscription(filled({ plan: '', price: '', period: '', next_payment: '', payment_card: '' }))).toBe(
      false,
    );
    for (const key of ['plan', 'price', 'period', 'next_payment', 'payment_card'] as const) {
      expect(hasSubscription({ ...EMPTY_SUBSCRIPTION, [key]: key === 'period' ? 'month' : 'x' })).toBe(true);
    }
  });

  it('trims every text field and leaves the period alone', () => {
    expect(
      trimSubscription({
        plan: ' Pro ',
        price: ' ¥720 ',
        period: 'month',
        next_payment: ' 2027-01-08 ',
        payment_card: ' xx ',
      }),
    ).toEqual(filled({ plan: 'Pro', price: '¥720', payment_card: 'xx' }));
  });

  it('compares every field, so whitespace alone does not count as a change', () => {
    expect(sameSubscription(filled(), filled())).toBe(true);
    expect(sameSubscription(filled(), filled({ payment_card: 'other' }))).toBe(false);
  });
});

describe('price and period wording', () => {
  it('joins the price and period, or shows whichever one is filled in', () => {
    expect(priceLabel(filled())).toBe('¥720/月');
    expect(priceLabel(filled({ period: 'year' }))).toBe('¥720/年');
    expect(priceLabel(filled({ period: '' }))).toBe('¥720');
    expect(priceLabel(filled({ price: '', period: 'month' }))).toBe('每月');
    expect(priceLabel(filled({ price: '', period: 'year' }))).toBe('每年');
    expect(priceLabel(EMPTY_SUBSCRIPTION)).toBe('');
  });
});

describe('next payment day counting', () => {
  it('counts whole local calendar days and ignores the time of day', () => {
    expect(daysUntilPayment('2027-01-01', NOW)).toBe(0);
    expect(daysUntilPayment('2027-01-02', NOW)).toBe(1);
    expect(daysUntilPayment('2027-01-08', NOW)).toBe(7);
    expect(daysUntilPayment('2026-12-31', NOW)).toBe(-1);
    expect(daysUntilPayment('2027-01-08', new Date(2027, 0, 1, 0, 1).getTime())).toBe(7);
    expect(daysUntilPayment('2027-01-08', new Date(2027, 0, 1, 23, 59).getTime())).toBe(7);
  });

  it('refuses anything that is not a real YYYY-MM-DD date', () => {
    for (const date of ['', '2027-1-8', '2027/01/08', '2027-02-30', 'soon']) {
      expect(daysUntilPayment(date, NOW), date).toBeNull();
    }
  });

  it('describes urgency from tomorrow through later than a week, and a passed date asks to check', () => {
    expect(paymentDue('2026-12-30', NOW)).toEqual({
      date: '2026-12-30',
      days: -2,
      tone: 'past',
      countdown: '已过 2 天，请核对',
    });
    expect(paymentDue('2027-01-01', NOW)).toMatchObject({ tone: 'today', countdown: '今天' });
    expect(paymentDue('2027-01-02', NOW)).toMatchObject({ tone: 'soon', countdown: '明天' });
    expect(paymentDue('2027-01-08', NOW)).toMatchObject({ tone: 'soon', countdown: '还有 7 天' });
    expect(paymentDue('2027-01-10', NOW)).toMatchObject({ tone: 'later', countdown: '还有 9 天' });
    expect(paymentDue('garbage', NOW)).toBeNull();
  });

  it('summarises the details for a tooltip', () => {
    expect(subscriptionSummary(filled(), NOW)).toBe(
      'Google AI Pro (5 TB) · ¥720/月 · 下次付款 2027-01-08（还有 7 天） · 支付卡：招商银行 Visa 尾号 1234',
    );
    expect(subscriptionSummary(filled({ plan: '', price: '', payment_card: '' }), NOW)).toBe(
      '每月 · 下次付款 2027-01-08（还有 7 天）',
    );
    expect(subscriptionSummary(filled({ next_payment: '2026-12-30' }), NOW)).toContain(
      '下次付款 2026-12-30（已过 2 天，请核对）',
    );
    expect(subscriptionSummary(filled({ plan: 'Pro', price: '', period: '', next_payment: '', payment_card: '' }), NOW)).toBe(
      'Pro',
    );
  });
});

describe('the renewal reminder starting one day before payment', () => {
  it('shows tomorrow, today and overdue labels, and nothing while more than a day away', () => {
    expect(renewalReminder(filled({ next_payment: '2027-01-02' }), NOW)).toEqual({
      date: '2027-01-02',
      days: 1,
      tone: 'tomorrow',
      label: '明天续费',
      detail:
        '续费提醒：明天续费（2027-01-02） · Google AI Pro (5 TB) · ¥720/月 · 招商银行 Visa 尾号 1234',
    });
    expect(renewalReminder(filled({ next_payment: '2027-01-01' }), NOW)).toMatchObject({
      days: 0,
      tone: 'today',
      label: '今天续费',
    });
    expect(renewalReminder(filled({ next_payment: '2026-12-30' }), NOW)).toMatchObject({
      days: -2,
      tone: 'past',
      label: '续费已过 2 天',
    });
    for (const next of ['2027-01-03', '2027-01-08']) {
      expect(renewalReminder(filled({ next_payment: next }), NOW), next).toBeNull();
    }
  });

  it('switches at local midnight and ignores missing or invalid details', () => {
    const dueTomorrow = filled({ next_payment: '2027-01-02' });
    expect(renewalReminder(dueTomorrow, new Date(2027, 0, 1, 23, 59).getTime())?.label).toBe(
      '明天续费',
    );
    expect(renewalReminder(dueTomorrow, new Date(2027, 0, 2, 0, 1).getTime())?.label).toBe(
      '今天续费',
    );
    expect(renewalReminder(undefined, NOW)).toBeNull();
    expect(renewalReminder(EMPTY_SUBSCRIPTION, NOW)).toBeNull();
    expect(renewalReminder(filled({ next_payment: '2027-02-30' }), NOW)).toBeNull();
    expect(renewalReminder(filled({ next_payment: 'soon' }), NOW)).toBeNull();
    expect(
      renewalReminder(
        { ...EMPTY_SUBSCRIPTION, next_payment: '2027-01-02' },
        NOW,
      )?.detail,
    ).toBe('续费提醒：明天续费（2027-01-02）');
  });
});

describe('accepting what the core will accept', () => {
  it('accepts filled details, blank details and real dates', () => {
    expect(subscriptionProblem(filled())).toBeNull();
    expect(subscriptionProblem(EMPTY_SUBSCRIPTION)).toBeNull();
    expect(subscriptionProblem(filled({ next_payment: '2028-02-29', payment_card: 'Amex ending 1234' }))).toBeNull();
    expect(subscriptionProblem(filled({ next_payment: '' }))).toBeNull();
  });

  it('explains the same limits the core keeps', () => {
    expect(subscriptionProblem(filled({ plan: 'x'.repeat(SUBSCRIPTION_LIMITS.plan + 1) }))).toBe(
      `订阅套餐最多 ${String(SUBSCRIPTION_LIMITS.plan)} 个字，且不能包含换行等控制字符`,
    );
    expect(subscriptionProblem(filled({ plan: 'Pro\nUltra' }))).toBe('订阅套餐不能包含换行等控制字符');
    expect(subscriptionProblem(filled({ price: 'x'.repeat(SUBSCRIPTION_LIMITS.price + 1) }))).toBe(
      `订阅金额最多 ${String(SUBSCRIPTION_LIMITS.price)} 个字，且不能包含换行等控制字符`,
    );
    expect(subscriptionProblem(filled({ payment_card: 'x'.repeat(SUBSCRIPTION_LIMITS.paymentCard + 1) }))).toBe(
      `支付卡最多 ${String(SUBSCRIPTION_LIMITS.paymentCard)} 个字，且不能包含换行等控制字符`,
    );
    expect(subscriptionProblem(filled({ payment_card: '4111\n1111' }))).toBe(
      '支付卡不能包含换行等控制字符',
    );
    expect(subscriptionProblem(filled({ period: 'week' as AccountSubscription['period'] }))).toBe(
      '付款周期只能选按月或按年',
    );
    expect(subscriptionProblem(filled({ next_payment: '2027/01/08' }))).toBe(
      '下次付款日期要写成 YYYY-MM-DD，例如 2027-01-08',
    );
    expect(subscriptionProblem(filled({ next_payment: '2027-02-30' }))).toBe(
      '下次付款日期不是有效的日期',
    );
  });

  it('refuses a full card number or more than four digits in the label, with the core’s explanation', () => {
    for (const card of ['4111111111111111', '1234 5678 9012 3456', '卡号 123456789']) {
      expect(subscriptionProblem(filled({ payment_card: card })), card).toBe(
        '支付卡只写名称或尾号（如「招商银行 Visa 尾号 1234」），不要填完整卡号或安全码',
      );
    }
  });
});
