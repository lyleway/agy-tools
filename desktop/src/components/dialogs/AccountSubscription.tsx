/**
 * [INPUT]
 * - components/ui/Button::Button (POS: 按钮)
 * - components/ui/Icon::Icon (POS: 图标)
 * - domain/format::localPart (POS: 文案格式化)
 * - domain/subscription::EMPTY_SUBSCRIPTION, PERIOD_OPTIONS, SUBSCRIPTION_LIMITS, hasSubscription,
 *   paymentDue, priceLabel, sameSubscription, subscriptionProblem, trimSubscription (POS: 账号订阅档案)
 * - domain/types::Account, AccountSubscription, SubscriptionPeriod (POS: 领域类型)
 * - state/accounts::useAccounts (POS: 账号状态仓库)
 * - state/ui::useUi (POS: 界面状态)
 * [OUTPUT]
 * - AccountSubscriptionPanel: 账号卡片里的订阅与付款摘要和编辑表单
 * [POS] 账号订阅与支付。账号卡片里的本机订阅档案：一行摘要展示套餐、金额/周期、下次付款倒计时与
 *       支付卡标签；点编辑在卡片内展开表单，Esc 放弃，保存后以核心返回的规范值为准，拒绝原因直接提示。
 */

import { useState } from 'react';
import type { ReactNode } from 'react';
import { localPart } from '../../domain/format';
import {
  EMPTY_SUBSCRIPTION,
  PERIOD_OPTIONS,
  SUBSCRIPTION_LIMITS,
  hasSubscription,
  paymentDue,
  priceLabel,
  sameSubscription,
  subscriptionProblem,
  trimSubscription,
} from '../../domain/subscription';
import type { Account, AccountSubscription, SubscriptionPeriod } from '../../domain/types';
import { useAccounts } from '../../state/accounts';
import { useUi } from '../../state/ui';
import { Button } from '../ui/Button';
import { Icon } from '../ui/Icon';

function interleave(parts: readonly ReactNode[]): ReactNode[] {
  return parts.flatMap((part, index) =>
    index === 0
      ? [part]
      : [
          <span key={`dot-${String(index)}`} aria-hidden="true" className="account-subscription__dot">
            ·
          </span>,
          part,
        ],
  );
}

function Summary({ subscription, now }: { subscription: AccountSubscription; now: number }) {
  const due = paymentDue(subscription.next_payment, now);
  const parts: ReactNode[] = [];
  if (subscription.plan !== '') {
    parts.push(
      <span key="plan" className="account-subscription__plan">
        {subscription.plan}
      </span>,
    );
  }
  const cost = priceLabel(subscription);
  if (cost !== '') {
    parts.push(
      <span key="cost" className="account-subscription__cost">
        {cost}
      </span>,
    );
  }
  if (due !== null) {
    parts.push(
      <span key="due" className="account-subscription__payment">
        <span className="account-subscription__date">下次付款 {due.date}</span>
        <span className={`account-subscription__due is-${due.tone}`}>{due.countdown}</span>
      </span>,
    );
  } else if (subscription.next_payment !== '') {
    parts.push(
      <span key="due" className="account-subscription__payment">
        下次付款 {subscription.next_payment}
      </span>,
    );
  }
  if (subscription.payment_card !== '') {
    parts.push(
      <span
        key="card"
        className="account-subscription__payment-card"
        title="支付卡标签，仅保存在本机"
      >
        <span className="account-subscription__card-label">支付卡</span>
        <span>{subscription.payment_card}</span>
      </span>,
    );
  }
  return <div className="account-subscription__summary">{interleave(parts)}</div>;
}

function Editor({
  account,
  onCancel,
  onSaved,
}: {
  account: Account;
  onCancel: () => void;
  onSaved: () => void;
}) {
  const setSubscription = useAccounts((state) => state.setSubscription);
  const notify = useUi((state) => state.notify);
  const name = localPart(account.email);
  const current = trimSubscription(account.subscription ?? EMPTY_SUBSCRIPTION);
  const [draft, setDraft] = useState<AccountSubscription>(() => ({ ...current }));
  const [saving, setSaving] = useState(false);

  const setText = (key: 'plan' | 'price' | 'next_payment' | 'payment_card', value: string) => {
    setDraft((previous) => ({ ...previous, [key]: value }));
  };

  const submit = async () => {
    if (saving) return;
    const cleaned = trimSubscription(draft);
    if (sameSubscription(cleaned, current)) {
      onSaved();
      return;
    }
    const problem = subscriptionProblem(cleaned);
    if (problem !== null) {
      notify(problem, 'error');
      return;
    }
    setSaving(true);
    const kept = await setSubscription(account.email, cleaned).finally(() => {
      setSaving(false);
    });
    if (kept) onSaved();
  };

  return (
    <form
      className="account-subscription__form"
      onSubmit={(event) => {
        event.preventDefault();
        void submit();
      }}
      onKeyDown={(event) => {
        if (event.key !== 'Escape') return;
        // The dialog closes on Esc; here it only gives up the edit.
        event.stopPropagation();
        event.preventDefault();
        if (!saving) onCancel();
      }}
    >
      <div className="account-subscription__grid">
        <label className="account-subscription__field account-subscription__field--plan">
          <span className="account-subscription__field-label">套餐</span>
          <input
            className="input account-subscription__input"
            aria-label={`${name} 的订阅套餐`}
            value={draft.plan}
            maxLength={SUBSCRIPTION_LIMITS.plan}
            placeholder="例如 Google AI Pro (5 TB)"
            autoComplete="off"
            spellCheck={false}
            onChange={(event) => {
              setText('plan', event.target.value);
            }}
          />
        </label>
        <label className="account-subscription__field account-subscription__field--price">
          <span className="account-subscription__field-label">金额</span>
          <input
            className="input account-subscription__input"
            aria-label={`${name} 的订阅金额`}
            value={draft.price}
            maxLength={SUBSCRIPTION_LIMITS.price}
            placeholder="例如 ¥720"
            autoComplete="off"
            spellCheck={false}
            onChange={(event) => {
              setText('price', event.target.value);
            }}
          />
        </label>
        <label className="account-subscription__field account-subscription__field--period">
          <span className="account-subscription__field-label">周期</span>
          <span className="select-wrap">
            <select
              className="select account-subscription__select"
              aria-label={`${name} 的付款周期`}
              value={draft.period}
              onChange={(event) => {
                setDraft((previous) => ({
                  ...previous,
                  period: event.target.value as SubscriptionPeriod,
                }));
              }}
            >
              {PERIOD_OPTIONS.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </select>
            <span className="select-wrap__chevron">
              <Icon name="chevron" size={12} />
            </span>
          </span>
        </label>
        <label className="account-subscription__field account-subscription__field--date">
          <span className="account-subscription__field-label">下次付款</span>
          <input
            type="date"
            className="input account-subscription__input"
            aria-label={`${name} 的下次付款日期`}
            value={draft.next_payment}
            onChange={(event) => {
              setText('next_payment', event.target.value);
            }}
          />
        </label>
        <label className="account-subscription__field account-subscription__field--card">
          <span className="account-subscription__field-label">支付卡</span>
          <input
            className="input account-subscription__input"
            aria-label={`${name} 的支付卡`}
            value={draft.payment_card}
            maxLength={SUBSCRIPTION_LIMITS.paymentCard}
            placeholder="如 招商银行 Visa 尾号 1234"
            title="只写发卡行或尾号，不要填完整卡号、有效期或安全码"
            autoComplete="off"
            spellCheck={false}
            onChange={(event) => {
              setText('payment_card', event.target.value);
            }}
          />
        </label>
      </div>
      <div className="account-subscription__form-foot">
        <span className="account-subscription__hint">
          仅保存在本机；支付卡只写名称或尾号，不要填完整卡号或安全码。
        </span>
        <div className="account-subscription__buttons">
          <Button
            small
            variant="ghost"
            disabled={saving}
            onClick={() => {
              onCancel();
            }}
          >
            取消
          </Button>
          <Button small variant="primary" type="submit" busy={saving} icon={<Icon name="check" size={12} />}>
            保存
          </Button>
        </div>
      </div>
    </form>
  );
}

export function AccountSubscriptionPanel({
  account,
  now,
}: {
  account: Account;
  now: number;
}) {
  const [editing, setEditing] = useState(false);
  const name = localPart(account.email);
  const subscription = hasSubscription(account.subscription) ? account.subscription : undefined;
  const filled = subscription !== undefined;
  const verb = filled ? '编辑' : '填写';
  return (
    <section
      className={`account-subscription${editing ? ' is-editing' : ''}`}
      aria-label={`${name} 的订阅与付款`}
    >
      <div className="account-subscription__head">
        <span className="account-subscription__badge" aria-hidden="true">
          <Icon name="card" size={14} />
        </span>
        <div className="account-subscription__headline">
          <span className="account-subscription__title">订阅与付款</span>
          {!editing &&
            (subscription !== undefined ? (
              <Summary subscription={subscription} now={now} />
            ) : (
              <span className="account-subscription__empty">未填写订阅与付款信息</span>
            ))}
        </div>
        {!editing && (
          <Button
            small
            variant="ghost"
            className="account-subscription__edit"
            aria-label={`${verb} ${name} 的订阅与付款`}
            icon={<Icon name="edit" size={12} />}
            onClick={() => {
              setEditing(true);
            }}
          >
            {verb}
          </Button>
        )}
      </div>
      {editing && (
        <Editor
          account={account}
          onCancel={() => {
            setEditing(false);
          }}
          onSaved={() => {
            setEditing(false);
          }}
        />
      )}
    </section>
  );
}