/**
 * [INPUT]
 * - components/ui/Avatar::Avatar (POS: 账号头像)
 * - components/ui/Gemini4Badge::Gemini4Badge (POS: Gemini 4 Neon, Gemini 4 Carbon 徽标)
 * - components/ui/Icon::Icon (POS: 图标)
 * - components/ui/QuotaBar::QuotaBar (POS: 额度条)
 * - components/ui/TierBadge::TierBadge (POS: 会员等级徽标)
 * - domain/format::localPart (POS: 文案格式化)
 * - domain/gemini4::hasGemini4 (POS: Gemini 4 Neon, Gemini 4 Carbon 支持判定)
 * - domain/modelChoices::canStartOn, groupStart (POS: 新会话候选与模型选项)
 * - domain/quota::FAMILIES, FAMILY_LABEL, FAMILY_SHORT_LABEL, HEALTH_TEXT, healthOf,
 *   remaining, selectable, sortAccounts, toneOf (POS: 额度读取与自动选号)
 * - domain/rotation::autoTarget, groupNames, membersOf (POS: 轮换分组)
 * - domain/types::Account, Family (POS: 领域类型)
 * [OUTPUT]
 * - AccountChoice: 账号单选
 * [POS] 账号选择。新会话的账号单选：在某个轮换分组里自动轮换，或指定一个账号（所选模型那个家族还有额度的
 *       在前）；不支持所选模型的账号不可选并说明原因。
 */

import type { KeyboardEvent, ReactNode } from 'react';
import { localPart } from '../../domain/format';
import { hasGemini4 } from '../../domain/gemini4';
import { canStartOn, groupStart } from '../../domain/modelChoices';
import {
  FAMILIES,
  FAMILY_LABEL,
  FAMILY_SHORT_LABEL,
  HEALTH_TEXT,
  healthOf,
  remaining,
  selectable,
  sortAccounts,
  toneOf,
} from '../../domain/quota';
import { autoTarget, groupNames, membersOf } from '../../domain/rotation';
import type { Account, Family } from '../../domain/types';
import { useUi } from '../../state/ui';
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
  /** The model chosen; a group starts on an account that can run it. */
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

/** Why a group cannot be started on: too few accounts, none usable, or none that has the model. */
function groupTrouble(members: readonly Account[]): string {
  if (members.length < 2) return '分组里至少要有 2 个账号才能自动轮换';
  return members.some(selectable) ? '分组里没有能用的账号支持这个模型' : '分组里的账号暂时都不能用';
}

function RotationText({ title, note }: { title: string; note: string }) {
  return (
    <>
      <span className="choice__icon">
        <Icon name="rotate" size={15} />
      </span>
      <span className="choice__text">
        <span className="choice__title">{title}</span>
        <span className="choice__sub">{note}</span>
      </span>
    </>
  );
}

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
  // Only what is shown follows the chosen account sort; which account a group starts on does not.
  const accountSort = useUi((state) => state.accountSort);
  const groups = groupNames(accounts).map((group) => ({
    group,
    target: autoTarget(group),
    pick: groupStart(accounts, group, model, modelLocked, now),
  }));
  const ordered = sortAccounts(accounts, family, now, accountSort);
  const options: Option[] = [
    ...groups.map(({ target, pick }) => ({ value: target, enabled: pick !== null })),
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
      {groups.length === 0 && (
        <Radio value="" checked={false} enabled={false} onSelect={() => undefined}>
          <RotationText title="自动轮换" note="还没有轮换分组，请先在账号管理里给账号设置分组" />
        </Radio>
      )}
      {groups.map(({ group, target, pick }) => (
        <Radio
          key={target}
          value={target}
          checked={value === target}
          enabled={pick !== null}
          onSelect={() => {
            onChange(target);
          }}
        >
          <RotationText
            title={`自动轮换 · ${group}`}
            note={
              pick === null
                ? groupTrouble(membersOf(accounts, group))
                : `从 ${localPart(pick.email)} 开始，额度用完自动换下一个`
            }
          />
        </Radio>
      ))}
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
