/**
 * Reading and writing one account's local subscription and payment details.
 *
 * [INPUT]
 * - domain/types::AccountSubscription, SubscriptionPeriod (POS: 领域类型)
 * [OUTPUT]
 * - EMPTY_SUBSCRIPTION / SUBSCRIPTION_LIMITS / PERIOD_OPTIONS: 空档案、长度限制与付款周期选项
 * - hasSubscription / trimSubscription / sameSubscription: 判断是否填写、整理与比较
 * - priceLabel / subscriptionSummary / paymentDue / daysUntilPayment: 文案与下次付款倒计时
 * - renewalReminder / RenewalReminder / RenewalTone: 提前一天起的续费提醒标志与悬停明细
 * - DueTone / PaymentDue: 下次付款的紧急程度与倒计时文案
 * - subscriptionProblem: 按核心同样的规则检查一份档案，返回中文原因或 null
 * [POS] 账号订阅档案。套餐、金额/周期、下次付款日期与支付卡标签的展示文案、日历天计算与校验；数据来自
 *       用户从 Google 订阅页抄下的本机记录，agy 不提供也不联网读取。
 */

import type { AccountSubscription, SubscriptionPeriod } from './types';

export const EMPTY_SUBSCRIPTION: AccountSubscription = {
  plan: '',
  price: '',
  period: '',
  next_payment: '',
  payment_card: '',
};

/** Limits matching the Python core (`agylib/account_subscriptions.py`). */
export const SUBSCRIPTION_LIMITS = {
  plan: 80,
  price: 32,
  paymentCard: 60,
  cardDigits: 4,
} as const;

export const PERIOD_OPTIONS: readonly { value: SubscriptionPeriod; label: string }[] = [
  { value: '', label: '未指定' },
  { value: 'month', label: '每月' },
  { value: 'year', label: '每年' },
];

const PERIOD_UNIT: Record<Exclude<SubscriptionPeriod, ''>, string> = {
  month: '月',
  year: '年',
};

const DAY_MS = 86_400_000;
const ISO_DATE = /^(\d{4})-(\d{2})-(\d{2})$/;
const DECIMAL_DIGIT = /\p{Nd}/u;

const PERIOD_WORDS: Record<Exclude<SubscriptionPeriod, ''>, string> = {
  month: '每月',
  year: '每年',
};

export function hasSubscription(
  subscription: AccountSubscription | undefined,
): subscription is AccountSubscription {
  return (
    subscription !== undefined &&
    (subscription.plan !== '' ||
      subscription.price !== '' ||
      subscription.period !== '' ||
      subscription.next_payment !== '' ||
      subscription.payment_card !== '')
  );
}

export function trimSubscription(subscription: AccountSubscription): AccountSubscription {
  return {
    plan: subscription.plan.trim(),
    price: subscription.price.trim(),
    period: subscription.period,
    next_payment: subscription.next_payment.trim(),
    payment_card: subscription.payment_card.trim(),
  };
}

export function sameSubscription(a: AccountSubscription, b: AccountSubscription): boolean {
  return (
    a.plan === b.plan &&
    a.price === b.price &&
    a.period === b.period &&
    a.next_payment === b.next_payment &&
    a.payment_card === b.payment_card
  );
}

/** The price as shown: `¥720/月`, just the price when no period is set, or `每月` alone. */
export function priceLabel(subscription: AccountSubscription): string {
  const period = subscription.period;
  if (subscription.price === '') return period === '' ? '' : PERIOD_WORDS[period];
  if (period === '') return subscription.price;
  return `${subscription.price}/${PERIOD_UNIT[period]}`;
}

function dateParts(value: string): readonly [number, number, number] | null {
  const match = ISO_DATE.exec(value);
  if (match === null) return null;
  const year = Number(match[1]);
  const month = Number(match[2]);
  const day = Number(match[3]);
  const probe = new Date(Date.UTC(year, month - 1, day));
  if (
    probe.getUTCFullYear() !== year ||
    probe.getUTCMonth() !== month - 1 ||
    probe.getUTCDate() !== day
  ) {
    return null;
  }
  return [year, month, day];
}

/** Whole calendar days from the local day of `now` to `nextPayment`; null when it is no date. */
export function daysUntilPayment(nextPayment: string, now: number): number | null {
  const parts = dateParts(nextPayment);
  if (parts === null) return null;
  const current = new Date(now);
  const today = Date.UTC(current.getFullYear(), current.getMonth(), current.getDate());
  const target = Date.UTC(parts[0], parts[1] - 1, parts[2]);
  return Math.round((target - today) / DAY_MS);
}

export type DueTone = 'past' | 'today' | 'soon' | 'later';

export interface PaymentDue {
  date: string;
  days: number;
  tone: DueTone;
  countdown: string;
}

/** The next payment date with its countdown and how urgent it is; null when unset or invalid. */
export function paymentDue(nextPayment: string, now: number): PaymentDue | null {
  const days = daysUntilPayment(nextPayment, now);
  if (days === null) return null;
  if (days < 0) {
    return { date: nextPayment, days, tone: 'past', countdown: `已过 ${String(-days)} 天，请核对` };
  }
  if (days === 0) return { date: nextPayment, days, tone: 'today', countdown: '今天' };
  const tone: DueTone = days <= 7 ? 'soon' : 'later';
  return { date: nextPayment, days, tone, countdown: days === 1 ? '明天' : `还有 ${String(days)} 天` };
}

export type RenewalTone = 'tomorrow' | 'today' | 'past';

export interface RenewalReminder {
  date: string;
  days: number;
  tone: RenewalTone;
  label: string;
  detail: string;
}

/**
 * The visible reminder starting one day before the next payment and staying until the date is
 * updated. Returns null when there is no valid date or it is still more than a day away.
 */
export function renewalReminder(
  subscription: AccountSubscription | undefined,
  now: number,
): RenewalReminder | null {
  if (subscription === undefined) return null;
  const days = daysUntilPayment(subscription.next_payment, now);
  if (days === null || days > 1) return null;
  const tone: RenewalTone = days < 0 ? 'past' : days === 0 ? 'today' : 'tomorrow';
  const label = days < 0 ? `续费已过 ${String(-days)} 天` : days === 0 ? '今天续费' : '明天续费';
  const detail = [`续费提醒：${label}（${subscription.next_payment}）`];
  if (subscription.plan !== '') detail.push(subscription.plan);
  const cost = priceLabel(subscription);
  if (cost !== '') detail.push(cost);
  if (subscription.payment_card !== '') detail.push(subscription.payment_card);
  return {
    date: subscription.next_payment,
    days,
    tone,
    label,
    detail: detail.join(' · '),
  };
}

/** One line for a tooltip: plan, price, next payment countdown and payment card. */
export function subscriptionSummary(subscription: AccountSubscription, now: number): string {
  const parts: string[] = [];
  if (subscription.plan !== '') parts.push(subscription.plan);
  const cost = priceLabel(subscription);
  if (cost !== '') parts.push(cost);
  const due = paymentDue(subscription.next_payment, now);
  if (due !== null) parts.push(`下次付款 ${due.date}（${due.countdown}）`);
  else if (subscription.next_payment !== '') parts.push(`下次付款 ${subscription.next_payment}`);
  if (subscription.payment_card !== '') parts.push(`支付卡：${subscription.payment_card}`);
  return parts.join(' · ');
}

function cleanText(value: string, label: string, limit: number): string | null {
  const cleaned = value.trim();
  const chars = Array.from(cleaned);
  if (chars.length > limit) return `${label}最多 ${String(limit)} 个字，且不能包含换行等控制字符`;
  if (
    chars.some((char) => {
      const code = char.codePointAt(0);
      return code === undefined || code < 32 || code === 127;
    })
  ) {
    return `${label}不能包含换行等控制字符`;
  }
  return null;
}

/** The same refusal the core gives, or null when the details are acceptable. */
export function subscriptionProblem(subscription: AccountSubscription): string | null {
  const cleaned = trimSubscription(subscription);
  const plan = cleanText(cleaned.plan, '订阅套餐', SUBSCRIPTION_LIMITS.plan);
  if (plan !== null) return plan;
  const price = cleanText(cleaned.price, '订阅金额', SUBSCRIPTION_LIMITS.price);
  if (price !== null) return price;
  const period: string = cleaned.period;
  if (period !== '' && period !== 'month' && period !== 'year') {
    return '付款周期只能选按月或按年';
  }
  if (cleaned.next_payment !== '') {
    if (dateParts(cleaned.next_payment) === null) {
      return ISO_DATE.test(cleaned.next_payment)
        ? '下次付款日期不是有效的日期'
        : '下次付款日期要写成 YYYY-MM-DD，例如 2027-01-08';
    }
  }
  const card = cleanText(cleaned.payment_card, '支付卡', SUBSCRIPTION_LIMITS.paymentCard);
  if (card !== null) return card;
  const digits = Array.from(cleaned.payment_card).filter((char) => DECIMAL_DIGIT.test(char)).length;
  if (digits > SUBSCRIPTION_LIMITS.cardDigits) {
    return '支付卡只写名称或尾号（如「招商银行 Visa 尾号 1234」），不要填完整卡号或安全码';
  }
  return null;
}