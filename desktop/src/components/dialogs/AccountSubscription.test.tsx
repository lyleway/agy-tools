import { act, waitFor, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { sampleSnapshot } from '../../bridge/mock-data';
import { accountOf, useAccounts } from '../../state/accounts';
import { useUi } from '../../state/ui';
import { card, openDialog } from '../../test/accountsDialog';
import { resetApp } from '../../test/harness';

beforeEach(() => {
  vi.useFakeTimers({ toFake: ['Date'] });
  vi.setSystemTime(Date.parse('2027-01-01T12:00:00'));
  resetApp();
});

afterEach(() => {
  vi.useRealTimers();
});

const toasts = () => useUi.getState().toasts.map((toast) => toast.message);
const panel = (email: string) => card(email).querySelector('.account-subscription') as HTMLElement;
const planBox = (email: string, name: string) =>
  within(card(email)).getByLabelText(`${name} 的订阅套餐`);
const priceBox = (email: string, name: string) =>
  within(card(email)).getByLabelText(`${name} 的订阅金额`);
const periodBox = (email: string, name: string) =>
  within(card(email)).getByRole('combobox', { name: `${name} 的付款周期` });
const dateBox = (email: string, name: string) =>
  within(card(email)).getByLabelText(`${name} 的下次付款日期`);
const cardBox = (email: string, name: string) =>
  within(card(email)).getByLabelText(`${name} 的支付卡`);

const save = async (user: Awaited<ReturnType<typeof openDialog>>['user'], email: string) => {
  await user.click(within(card(email)).getByRole('button', { name: '保存' }));
};

describe('the subscription and payment details on an account card', () => {
  it('shows a filled summary with its countdown and card label, and invites an empty account to fill it in', async () => {
    await openDialog();

    const bob = within(card('bob.work@gmail.com'));
    expect(bob.getByText('Google AI Pro (5 TB)')).toBeInTheDocument();
    expect(bob.getByText('¥720/月')).toBeInTheDocument();
    expect(bob.getByText('下次付款 2027-01-05')).toBeInTheDocument();
    expect(bob.getByText('还有 4 天')).toHaveClass('is-soon');
    expect(bob.getByText('招商银行 Visa 尾号 1234')).toBeInTheDocument();

    const alice = within(card('alice@gmail.com'));
    expect(alice.getByText('未填写订阅与付款信息')).toBeInTheDocument();
    expect(alice.getByRole('button', { name: '填写 alice 的订阅与付款' })).toBeInTheDocument();
  });

  it('shows a renewal reminder badge on the card header and keeps it when collapsed', async () => {
    const snapshot = sampleSnapshot();
    const bob = snapshot.accounts.find((account) => account.email === 'bob.work@gmail.com');
    const alice = snapshot.accounts.find((account) => account.email === 'alice@gmail.com');
    const carol = snapshot.accounts.find((account) => account.email === 'carol@gmail.com');
    if (bob?.subscription === undefined || alice === undefined || carol === undefined) {
      throw new Error('sample accounts are missing');
    }
    bob.subscription = { ...bob.subscription, next_payment: '2027-01-02' };
    alice.subscription = {
      plan: 'Google AI Pro (5 TB)',
      price: '¥720',
      period: 'month',
      next_payment: '2027-01-01',
      payment_card: '',
    };
    carol.subscription = {
      plan: '',
      price: '',
      period: '',
      next_payment: '2026-12-30',
      payment_card: '',
    };
    const { user } = await openDialog(snapshot);

    const upcoming = within(card('bob.work@gmail.com')).getByText('明天续费');
    expect(upcoming).toHaveClass('account-card__renewal', 'tone-warn');
    expect(upcoming).toHaveAttribute('title', expect.stringContaining('续费提醒：明天续费（2027-01-02）'));
    expect(upcoming).toHaveAttribute('title', expect.stringContaining('¥720/月'));
    expect(within(card('alice@gmail.com')).getByText('今天续费')).toHaveClass(
      'account-card__renewal',
      'tone-warn',
    );
    expect(within(card('carol@gmail.com')).getByText('续费已过 2 天')).toHaveClass(
      'account-card__renewal',
      'tone-low',
    );

    await user.click(
      within(card('bob.work@gmail.com')).getByRole('button', { name: '收起 bob.work' }),
    );
    expect(within(card('bob.work@gmail.com')).getByText('明天续费')).toBeInTheDocument();
  });

  it('edits every field, saves with the button and shows what the core kept', async () => {
    const { bridge, user } = await openDialog();
    await user.click(within(card('alice@gmail.com')).getByRole('button', { name: '填写 alice 的订阅与付款' }));

    expect(planBox('alice@gmail.com', 'alice')).toHaveValue('');
    await user.type(planBox('alice@gmail.com', 'alice'), 'Google AI Pro (5 TB)');
    await user.type(priceBox('alice@gmail.com', 'alice'), 'JP¥720');
    await user.selectOptions(periodBox('alice@gmail.com', 'alice'), 'month');
    await user.type(dateBox('alice@gmail.com', 'alice'), '2027-01-08');
    await user.type(cardBox('alice@gmail.com', 'alice'), 'xx');
    await save(user, 'alice@gmail.com');

    await waitFor(() => {
      expect(within(card('alice@gmail.com')).getByText('Google AI Pro (5 TB)')).toBeInTheDocument();
    });
    expect(within(card('alice@gmail.com')).getByText('JP¥720/月')).toBeInTheDocument();
    expect(within(card('alice@gmail.com')).getByText('还有 7 天')).toBeInTheDocument();
    expect(within(card('alice@gmail.com')).getByText('xx')).toBeInTheDocument();
    expect(accountOf(await bridge.accounts(), 'alice@gmail.com')?.subscription).toEqual({
      plan: 'Google AI Pro (5 TB)',
      price: 'JP¥720',
      period: 'month',
      next_payment: '2027-01-08',
      payment_card: 'xx',
    });
    expect(toasts()).toEqual([]);
  });

  it('saves with Enter and asks the core for nothing when nothing changed', async () => {
    const { bridge, user } = await openDialog();
    await user.click(within(card('bob.work@gmail.com')).getByRole('button', { name: '编辑 bob.work 的订阅与付款' }));
    const setSubscription = vi.spyOn(bridge, 'setSubscription');

    await user.type(planBox('bob.work@gmail.com', 'bob.work'), '{Enter}');
    expect(setSubscription).not.toHaveBeenCalled();
    expect(within(card('bob.work@gmail.com')).getByText('Google AI Pro (5 TB)')).toBeInTheDocument();

    await user.click(within(card('bob.work@gmail.com')).getByRole('button', { name: '编辑 bob.work 的订阅与付款' }));
    await user.clear(cardBox('bob.work@gmail.com', 'bob.work'));
    await user.type(cardBox('bob.work@gmail.com', 'bob.work'), '招商银行 Visa 尾号 5678{Enter}');
    await waitFor(() => {
      expect(within(card('bob.work@gmail.com')).getByText('招商银行 Visa 尾号 5678')).toBeInTheDocument();
    });
    expect(accountOf(await bridge.accounts(), 'bob.work@gmail.com')?.subscription?.payment_card).toBe(
      '招商银行 Visa 尾号 5678',
    );
  });

  it('clears every detail when all fields are emptied and saved', async () => {
    const { bridge, user } = await openDialog();
    await user.click(within(card('bob.work@gmail.com')).getByRole('button', { name: '编辑 bob.work 的订阅与付款' }));
    await user.clear(planBox('bob.work@gmail.com', 'bob.work'));
    await user.clear(priceBox('bob.work@gmail.com', 'bob.work'));
    await user.selectOptions(periodBox('bob.work@gmail.com', 'bob.work'), '');
    await user.clear(dateBox('bob.work@gmail.com', 'bob.work'));
    await user.clear(cardBox('bob.work@gmail.com', 'bob.work'));
    await save(user, 'bob.work@gmail.com');

    await waitFor(() => {
      expect(within(card('bob.work@gmail.com')).getByText('未填写订阅与付款信息')).toBeInTheDocument();
    });
    expect(accountOf(await bridge.accounts(), 'bob.work@gmail.com')?.subscription).toBeUndefined();
    expect(toasts()).toEqual([]);
  });

  it('refuses a full card number before the core is asked, says why and keeps the draft open', async () => {
    const { bridge, user } = await openDialog();
    await user.click(within(card('alice@gmail.com')).getByRole('button', { name: '填写 alice 的订阅与付款' }));
    const setSubscription = vi.spyOn(bridge, 'setSubscription');
    await user.type(cardBox('alice@gmail.com', 'alice'), '4111111111111111');
    await save(user, 'alice@gmail.com');

    expect(toasts()).toEqual([
      '支付卡只写名称或尾号（如「招商银行 Visa 尾号 1234」），不要填完整卡号或安全码',
    ]);
    expect(setSubscription).not.toHaveBeenCalled();
    expect(within(card('alice@gmail.com')).getByRole('button', { name: '保存' })).toBeInTheDocument();
  });

  it('gives the edit up with Esc, leaving the dialog open and the details as they were', async () => {
    useUi.getState().open({ kind: 'accounts' });
    const { bridge, user } = await openDialog();
    const setSubscription = vi.spyOn(bridge, 'setSubscription');
    await user.click(within(card('bob.work@gmail.com')).getByRole('button', { name: '编辑 bob.work 的订阅与付款' }));

    await user.type(planBox('bob.work@gmail.com', 'bob.work'), ' changed{Escape}');

    expect(useUi.getState().dialogs.map((dialog) => dialog.kind)).toEqual(['accounts']);
    expect(within(card('bob.work@gmail.com')).getByText('Google AI Pro (5 TB)')).toBeInTheDocument();
    expect(setSubscription).not.toHaveBeenCalled();
  });

  it('marks a passed payment date as needing a check, and shows what was changed elsewhere after a reload', async () => {
    vi.setSystemTime(Date.parse('2027-01-06T12:00:00'));
    const { bridge } = await openDialog();

    expect(within(card('bob.work@gmail.com')).getByText('已过 1 天，请核对')).toHaveClass('is-past');

    await bridge.setSubscription('alice@gmail.com', {
      plan: 'Google AI Ultra',
      price: '¥1,400',
      period: 'month',
      next_payment: '2027-02-01',
      payment_card: '招行 Visa 尾号 1234',
    });
    await act(() => useAccounts.getState().load());
    expect(within(card('alice@gmail.com')).getByText('Google AI Ultra')).toBeInTheDocument();
    expect(within(card('alice@gmail.com')).getByText('¥1,400/月')).toBeInTheDocument();
    expect(panel('alice@gmail.com')).not.toHaveClass('is-editing');
  });
});
