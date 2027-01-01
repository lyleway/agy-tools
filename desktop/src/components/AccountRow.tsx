/**
 * [INPUT]
 * - components/ui/Avatar::Avatar (POS: 账号头像)
 * - components/ui/Gemini4Badge::Gemini4Badge (POS: Gemini 4 Neon, Gemini 4 Carbon 徽标)
 * - components/ui/Icon::Icon (POS: 图标)
 * - components/ui/QuotaBar::QuotaBar (POS: 额度条)
 * - components/ui/TierBadge::TierBadge (POS: 会员等级徽标)
 * - components/ui/WaveBars::WaveBars (POS: 运行指示)
 * - domain/format::compactResetLabel, localPart, resetLabel (POS: 文案格式化)
 * - domain/subscription::hasSubscription, renewalReminder, subscriptionSummary (POS: 账号订阅档案)
 * - domain/gemini4::hasGemini4, modelsOf (POS: Gemini 4 Neon, Gemini 4 Carbon 支持判定)
 * - domain/quota::AccountHealth, bucketPct, FAMILIES, FAMILY_LABEL, FAMILY_SHORT_LABEL,
 *   familyKeys, HEALTH_TEXT, healthOf, selectable, staleReason, toneOf, unlistedWindowNote,
 *   verifyUrlOf, WINDOW_LABELS (POS: 额度读取与自动选号)
 * - domain/types::Account, Family (POS: 领域类型)
 * - domain/warmup::WARMUP_LABELS, warmupStateOf, warmupTitle (POS: 每周额度预热状态)
 * - components/ui/WarmupBadge::WarmupBadge (POS: 预热状态标签)
 * - state/commands::openAccounts (POS: 用户命令)
 * [OUTPUT]
 * - AccountRow: 额度栏里的账号行
 * [POS] 账号行。额度栏里的一个账号：轮换分组、两个家族各自的 5 小时与每周额度和重置倒计时，
 *       每个家族的待预热/预热中/已自动预热状态，临近或已过续费日时在行内显示续费提醒标志，
 *       悬停显示邮箱、可用模型与订阅摘要；不能用的账号只说明原因，要先验证的账号提示去账号管理里验证。
 *       点击整行打开账号管理并定位到这个账号。
 */

import { compactResetLabel, localPart, resetLabel } from '../domain/format';
import { hasSubscription, renewalReminder, subscriptionSummary } from '../domain/subscription';
import { hasGemini4, modelsOf } from '../domain/gemini4';
import {
  FAMILIES,
  FAMILY_LABEL,
  FAMILY_SHORT_LABEL,
  HEALTH_TEXT,
  WINDOW_LABELS,
  bucketPct,
  familyKeys,
  healthOf,
  selectable,
  staleReason,
  toneOf,
  unlistedWindowNote,
  verifyUrlOf,
  type AccountHealth,
  type StaleReason,
} from '../domain/quota';
import type { Account, Family } from '../domain/types';
import { WARMUP_LABELS, warmupStateOf, warmupTitle } from '../domain/warmup';
import { openAccounts } from '../state/commands';
import { Avatar } from './ui/Avatar';
import { Gemini4Badge } from './ui/Gemini4Badge';
import { Icon } from './ui/Icon';
import { QuotaBar } from './ui/QuotaBar';
import { TierBadge } from './ui/TierBadge';
import { WarmupBadge } from './ui/WarmupBadge';
import { WaveBars } from './ui/WaveBars';

interface WindowCellProps {
  account: Account;
  family: Family;
  index: 0 | 1;
  now: number;
}

function WindowCell({ account, family, index, now }: WindowCellProps) {
  const key = familyKeys(family)[index];
  const bucket = account.quota.buckets?.[key];
  const pct = bucketPct(bucket, now);
  const tone = toneOf(pct);
  const label = `${localPart(account.email)} 的 ${FAMILY_LABEL[family]} ${WINDOW_LABELS[index]}额度`;
  const title =
    unlistedWindowNote(account.quota, key, now) ?? (bucket ? resetLabel(bucket.reset, now) : undefined);
  return (
    <span className="window-cell" title={title}>
      <span className="window-cell__line">
        <span className={`window-cell__pct tone-${tone}`}>
          {pct === null ? '—' : `${String(pct)}%`}
        </span>
        <span className="window-cell__reset">
          {bucket ? compactResetLabel(bucket.reset, now) : ''}
        </span>
      </span>
      <QuotaBar pct={pct} tone={tone} label={label} />
    </span>
  );
}

/** Why the account shows no (or old) numbers; null when its numbers are current. */
function noteOf(
  health: AccountHealth,
  stale: StaleReason | null,
  verifyUrl: string | undefined,
): { text: string; hint?: string; urgent?: boolean } | null {
  // The whole row is one button that opens the account manager, where the verify action lives.
  if (verifyUrl) return { text: '需验证', hint: '点开账号管理，再点「去验证」', urgent: true };
  if (health !== 'ok') return { text: HEALTH_TEXT[health] };
  if (stale === null) return null;
  return { text: stale.badge, hint: stale.detail, urgent: stale.suggestRelogin };
}

/** The email, the models each family offers and the subscription details, for the hover tooltip. */
function titleOf(account: Account, now: number): string {
  const offered = FAMILIES.flatMap((family) => {
    const models = modelsOf(account, family);
    return models.length > 0 ? [`${FAMILY_LABEL[family]}：${models.join('、')}`] : [];
  });
  const lines = [account.email, ...offered];
  for (const family of FAMILIES) {
    const state = warmupStateOf(account, family, now);
    if (state !== null) {
      lines.push(`${FAMILY_LABEL[family]}：${WARMUP_LABELS[state.status]}（${warmupTitle(state, now)}）`);
    }
  }
  const reminder = renewalReminder(account.subscription, now);
  if (reminder !== null) lines.push(`续费提醒：${reminder.label}（${reminder.date}）`);
  if (hasSubscription(account.subscription)) {
    const summary = subscriptionSummary(account.subscription, now);
    if (summary !== '') lines.push(`订阅：${summary}`);
  }
  return lines.join('\n');
}

export function AccountRow({
  account,
  now,
  active = false,
  busy = false,
}: {
  account: Account;
  now: number;
  active?: boolean;
  busy?: boolean;
}) {
  const health = healthOf(account);
  const stale = staleReason(account.quota);
  const note = noteOf(health, stale, verifyUrlOf(account));
  const reminder = renewalReminder(account.subscription, now);
  const rowClass = [
    'account-row',
    health === 'ok' ? '' : 'is-muted',
    active ? 'is-current' : '',
  ]
    .filter(Boolean)
    .join(' ');
  return (
    <li>
      <button
        className={rowClass}
        aria-current={active ? 'true' : undefined}
        onClick={() => {
          openAccounts(account.email);
        }}
        title={titleOf(account, now)}
      >
        <span className="account-row__line">
          <Avatar email={account.email} size={20} />
          <span className="account-row__name">{localPart(account.email)}</span>
          {busy && <WaveBars className="account-row__busy" title="当前正在使用中" label="正在使用中" />}
          <TierBadge tier={account.tier} />
          <Gemini4Badge support={hasGemini4(account)} compact />
          {reminder !== null && (
            <span
              className={`account-row__renewal tone-${reminder.tone === 'past' ? 'low' : 'warn'}`}
            >
              <Icon name="alert" size={9} />
              {reminder.label}
            </span>
          )}
          {account.rotation_group !== null && selectable(account) && (
            <span className="account-row__rotation" title={`轮换分组：${account.rotation_group}`}>
              <Icon name="rotate" size={9} />
              <span className="account-row__group">{account.rotation_group}</span>
            </span>
          )}
          {note !== null && (
            <span
              className={`account-row__note${note.urgent ? ' is-urgent' : ''}`}
              title={note.hint}
            >
              {note.text}
            </span>
          )}
        </span>
        {health === 'ok' && (
          <span className="account-row__quotas">
            {FAMILIES.some((family) => warmupStateOf(account, family, now) !== null) && (
              <span className="account-row__warmups">
                {FAMILIES.map((family) => {
                  const state = warmupStateOf(account, family, now);
                  if (state === null) return null;
                  return (
                    <span key={family} className="account-row__warmup">
                      <span className="account-row__warmup-family">
                        {FAMILY_SHORT_LABEL[family]}
                      </span>
                      <WarmupBadge state={state} now={now} />
                    </span>
                  );
                })}
              </span>
            )}
            {FAMILIES.map((family) => (
              <span key={family} className="quota-grid">
                <span className="account-row__family" title={FAMILY_LABEL[family]}>
                  {FAMILY_SHORT_LABEL[family]}
                </span>
                <WindowCell account={account} family={family} index={0} now={now} />
                <WindowCell account={account} family={family} index={1} now={now} />
              </span>
            ))}
          </span>
        )}
      </button>
    </li>
  );
}
