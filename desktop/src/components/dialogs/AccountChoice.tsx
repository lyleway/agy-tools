/**
 * [INPUT]
 * - components/ui/Avatar::Avatar (POS: 账号头像)
 * - components/ui/Gemini4Badge::Gemini4Badge (POS: Gemini 4 徽标)
 * - components/ui/Icon::Icon (POS: 图标)
 * - components/ui/QuotaBar::QuotaBar (POS: 额度条)
 * - components/ui/TierBadge::TierBadge (POS: 会员等级徽标)
 * - domain/format::localPart (POS: 文案格式化)
 * - domain/gemini4::hasGemini4 (POS: Gemini 4 支持判定)
 * - domain/modelChoices::canStartOn (POS: 新会话候选与模型选项)
 * - domain/quota::autoPick, FAMILIES, FAMILY_LABEL, FAMILY_SHORT_LABEL, HEALTH_TEXT, healthOf,
 *   orderByQuota, remaining, rotationPool, selectable, toneOf (POS: 额度读取与自动选号)
 * - domain/types::Account, AUTO, Family (POS: 领域类型)
 * [OUTPUT]
 * - AccountChoice: 账号单选
 * [POS] 账号选择。新会话的账号单选：自动轮换，或指定一个账号（所选模型那个家族还有额度的在前）；
 *       不支持所选模型的账号不可选并说明原因。
 */

import type { KeyboardEvent, ReactNode } from 'react';
import { localPart } from '../../domain/format';
import { hasGemini4 } from '../../domain/gemini4';
import { canStartOn } from '../../domain/modelChoices';
import {
  FAMILIES,
  FAMILY_LABEL,
  FAMILY_SHORT_LABEL,
  HEALTH_TEXT,
  autoPick,
  healthOf,
  orderByQuota,
  remaining,
  rotationPool,
  selectable,
  toneOf,
} from '../../domain/quota';
import { AUTO } from '../../domain/types';
import type { Account, Family } from '../../domain/types';
import { Avatar } from '../ui/Avatar';
import { Gemini4Badge } from '../ui/Gemini4Badge';
import { Icon } from '../ui/Icon';
import { QuotaBar } from '../ui/QuotaBar';
import { TierBadge } from '../ui/TierBadge';

interface AccountChoiceProps {
  accounts: Account[];
  value: string;
  onChange: (value: string) => void;
  family: Family | null;
  /** The model chosen; auto rotation starts on an account that can run it. */
  model: string;
  /** The model cannot change, so an account that cannot run it is not offered. */
  modelLocked: boolean;
  now: number;
}

interface Option {
  value: string;
  enabled: boolean;
}

const STEP_OF_KEY: Record<string, 1 | -1 | undefined> = {
  ArrowDown: 1,
  ArrowRight: 1,
  ArrowUp: -1,
  ArrowLeft: -1,
};

const wrap = (index: number, length: number): number => ((index % length) + length) % length;

function Radio({
  value,
  checked,
  enabled,
  onSelect,
  children,
}: {
  value: string;
  checked: boolean;
  enabled: boolean;
  onSelect: () => void;
  children: ReactNode;
}) {
  return (
    <button
      type="button"
      role="radio"
      data-value={value}
      aria-checked={checked}
      disabled={!enabled}
      tabIndex={checked ? 0 : -1}
      className={`choice${checked ? ' is-selected' : ''}`}
      onClick={onSelect}
    >
      <span className="choice__radio" aria-hidden="true" />
      {children}
    </button>
  );
}

export function AccountChoice({
  accounts,
  value,
  onChange,
  family,
  model,
  modelLocked,
  now,
}: AccountChoiceProps) {
  // Only what is shown follows the order of quota; which account auto rotation starts on does not.
  const pick = autoPick(accounts, family, now, model);
  const ordered = orderByQuota(accounts, family, now);
  const options: Option[] = [
    { value: AUTO, enabled: pick !== null },
    ...ordered.map((account) => ({
      value: account.email,
      enabled: canStartOn(account, model, modelLocked),
    })),
  ];

  const move = (event: KeyboardEvent<HTMLDivElement>) => {
    const step = STEP_OF_KEY[event.key];
    if (step === undefined) return;
    event.preventDefault();
    const index = options.findIndex((option) => option.value === value);
    for (let offset = 1; offset <= options.length; offset++) {
      const next = options[wrap(index + step * offset, options.length)];
      if (next?.enabled) {
        onChange(next.value);
        event.currentTarget.querySelector<HTMLElement>(`[data-value="${CSS.escape(next.value)}"]`)?.focus();
        return;
      }
    }
  };

  return (
    <div className="choices" role="radiogroup" aria-label="使用哪个账号" onKeyDown={move}>
      <Radio
        value={AUTO}
        checked={value === AUTO}
        enabled={pick !== null}
        onSelect={() => {
          onChange(AUTO);
        }}
      >
        <span className="choice__icon">
          <Icon name="rotate" size={15} />
        </span>
        <span className="choice__text">
          <span className="choice__title">自动轮换</span>
          <span className="choice__sub">
            {pick === null
              ? rotationPool(accounts).length === 0
                ? '没有参与轮换的账号，请先在账号管理里开启'
                : '参与轮换的账号都不支持这个模型'
              : `从 ${localPart(pick.email)} 开始，额度用完自动换下一个`}
          </span>
        </span>
      </Radio>
      {ordered.map((account) => {
        const health = healthOf(account);
        const usable = health === 'ok' || health === 'unreachable' || health === 'pending';
        const enabled = canStartOn(account, model, modelLocked);
        return (
          <Radio
            key={account.email}
            value={account.email}
            checked={value === account.email}
            enabled={enabled}
            onSelect={() => {
              onChange(account.email);
            }}
          >
            <Avatar email={account.email} size={26} />
            <span className="choice__text">
              <span className="choice__head">
                <span className="choice__title">{account.email}</span>
                <TierBadge tier={account.tier} />
                <Gemini4Badge support={hasGemini4(account)} />
              </span>
              {selectable(account) && !enabled ? (
                <span className="choice__sub choice__sub--warn">不支持这个会话的模型</span>
              ) : health === 'ok' || health === 'unreachable' ? (
                <span className="choice__quotas">
                  {FAMILIES.map((pool) => {
                    const pct = remaining(account.quota, pool, now);
                    const tone = toneOf(pct);
                    const dimmed = family !== null && family !== pool;
                    return (
                      <span key={pool} className={`choice__quota${dimmed ? ' is-dimmed' : ''}`}>
                        <span className="choice__pool">{FAMILY_SHORT_LABEL[pool]}</span>
                        <QuotaBar
                          pct={pct}
                          tone={tone}
                          label={`${account.email} 的 ${FAMILY_LABEL[pool]} 额度`}
                        />
                        <span className={`tone-${tone}`}>{pct === null ? '—' : `${String(pct)}%`}</span>
                      </span>
                    );
                  })}
                </span>
              ) : (
                !usable && <span className="choice__sub choice__sub--warn">{HEALTH_TEXT[health]}</span>
              )}
            </span>
          </Radio>
        );
      })}
    </div>
  );
}
