/**
 * [INPUT]
 * - bridge::getBridge (POS: 后端桥入口)
 * - components/ui/Avatar::Avatar (POS: 账号头像)
 * - components/ui/Button::Button (POS: 按钮)
 * - components/ui/Gemini4Badge::Gemini4Badge (POS: Gemini 4 Neon, Gemini 4 Carbon 徽标)
 * - components/ui/Icon::Icon (POS: 图标)
 * - components/ui/QuotaBar::QuotaBar (POS: 额度条)
 * - components/ui/TierBadge::TierBadge (POS: 会员等级徽标)
 * - components/dialogs/AccountQuotaEstimate::AccountQuotaEstimate (POS: 账号额度估算)
 * - components/dialogs/AccountSubscription::AccountSubscriptionPanel (POS: 账号订阅与支付)
 * - components/dialogs/AccountTraits::AccountTraits (POS: 卡片里的别名与权重)
 * - components/dialogs/AppAccount::AppInUseNote, AppInUseTag, UseInAppButton (POS: 卡片里的 Antigravity 桌面应用部分)
 * - components/dialogs/GroupPicker::GroupPicker (POS: 轮换分组选择)
 * - components/ui/WarmupBadge::WarmupBadge (POS: 预热状态标签)
 * - domain/format::localPart, resetLabel (POS: 文案格式化)
 * - domain/gemini4::hasGemini4, isGemini4, modelsOf (POS: Gemini 4 Neon, Gemini 4 Carbon 支持判定)
 * - domain/quota::bucketPct, FAMILIES, FAMILY_LABEL, familyKeys, HEALTH_TEXT, healthOf, remaining,
 *   staleReason, toneOf, unlistedWindowNote, verifyUrlOf, WINDOW_LABELS
 *   (POS: 额度读取与自动选号)
 * - domain/region::REGION_MARK, regionOf, RESTRICTED_NOTE (POS: 账号地区)
 * - domain/subscription::renewalReminder (POS: 账号订阅档案)
 * - domain/types::Account, Family (POS: 领域类型)
 * - domain/warmup::warmupStateOf (POS: 每周额度预热状态)
 * - state/accounts::useAccounts (POS: 账号状态)
 * - state/ui::useUi (POS: 界面状态)
 * [OUTPUT]
 * - AccountCard: 账号卡片
 * [POS] 账号卡片。一个账号的卡片：会员类型、续费提醒与地区受限提示、Gemini 4 Neon/Carbon 标记、
 *       各家族额度与待预热/预热中/已自动预热状态、轮换分组、别名与权重、订阅与付款信息、
 *       Antigravity 桌面应用的使用标记与切换、重新登录与移除；被定位时短暂高亮。
 */

import { Fragment, useState } from 'react';
import { getBridge } from '../../bridge';
import { resetLabel, localPart } from '../../domain/format';
import { hasGemini4, isGemini4, modelsOf } from '../../domain/gemini4';
import {
  FAMILIES,
  FAMILY_LABEL,
  HEALTH_TEXT,
  WINDOW_LABELS,
  bucketPct,
  familyKeys,
  healthOf,
  remaining,
  staleReason,
  toneOf,
  unlistedWindowNote,
  verifyUrlOf,
} from '../../domain/quota';
import { REGION_MARK, RESTRICTED_NOTE, regionOf } from '../../domain/region';
import { renewalReminder } from '../../domain/subscription';
import type { Account, Family } from '../../domain/types';
import { warmupStateOf } from '../../domain/warmup';
import { useAccounts } from '../../state/accounts';
import { useUi } from '../../state/ui';
import { Avatar } from '../ui/Avatar';
import { Button } from '../ui/Button';
import { Gemini4Badge } from '../ui/Gemini4Badge';
import { Icon } from '../ui/Icon';
import { QuotaBar } from '../ui/QuotaBar';
import { TierBadge } from '../ui/TierBadge';
import { WarmupBadge } from '../ui/WarmupBadge';
import { AccountQuotaEstimate } from './AccountQuotaEstimate';
import { AccountSubscriptionPanel } from './AccountSubscription';
import { AccountTraits } from './AccountTraits';
import { AppInUseNote, AppInUseTag, UseInAppButton } from './AppAccount';
import { GroupPicker } from './GroupPicker';

function QuotaRow({
  account,
  family,
  index,
  now,
}: {
  account: Account;
  family: Family;
  index: 0 | 1;
  now: number;
}) {
  const key = familyKeys(family)[index];
  const bucket = account.quota.buckets?.[key];
  const pct = bucketPct(bucket, now);
  const tone = toneOf(pct);
  return (
    <div className="quota-row" title={unlistedWindowNote(account.quota, key, now)}>
      <span className="quota-row__window">{WINDOW_LABELS[index]}</span>
      <QuotaBar pct={pct} tone={tone} label={`${FAMILY_LABEL[family]} ${WINDOW_LABELS[index]}额度`} />
      <span className={`quota-row__pct tone-${tone}`}>{pct === null ? '—' : `${String(pct)}%`}</span>
      <span className="quota-row__reset">{bucket ? resetLabel(bucket.reset, now) : ''}</span>
    </div>
  );
}

/** The account's own models of a family; Gemini 4 Neon and Carbon stand out. Always one grid row. */
function Models({ names }: { names: readonly string[] }) {
  return (
    <span className="quotas__members">
      {names.map((name, index) => (
        <Fragment key={name}>
          {index > 0 && '、'}
          <span className={isGemini4(name) ? 'quotas__model--next' : undefined}>{name}</span>
        </Fragment>
      ))}
    </span>
  );
}

function Quotas({ account, now }: { account: Account; now: number }) {
  return (
    <div className="quotas">
      {FAMILIES.map((family) => (
        <div key={family} className="quotas__family">
          <span className="quotas__name">
            {FAMILY_LABEL[family]}
            <WarmupBadge state={warmupStateOf(account, family, now)} now={now} />
          </span>
          <Models names={modelsOf(account, family)} />
          <QuotaRow account={account} family={family} index={0} now={now} />
          <QuotaRow account={account} family={family} index={1} now={now} />
        </div>
      ))}
    </div>
  );
}

export function AccountCard({
  account,
  groups,
  now,
  located = false,
}: {
  account: Account;
  /** The rotation groups in use, to pick from. */
  groups: readonly string[];
  now: number;
  /** Briefly highlight this card as the account Account Management was opened for. */
  located?: boolean;
}) {
  const remove = useAccounts((state) => state.remove);
  const openCountryPage = useAccounts((state) => state.openCountryPage);
  const refreshQuota = useAccounts((state) => state.refreshQuota);
  const refreshState = useAccounts((state) => state.refresh);
  const refreshBusy = refreshState !== null;
  const refreshingThis =
    refreshState !== null &&
    (refreshState.targetEmail === undefined || refreshState.targetEmail === account.email);
  const openDialog = useUi((state) => state.open);
  const [confirming, setConfirming] = useState(false);
  const [collapsed, setCollapsed] = useState(false);
  const health = healthOf(account);
  const region = regionOf(account);
  const showQuota = health === 'ok';
  const stale = staleReason(account.quota);
  const verifyUrl = verifyUrlOf(account);
  const geminiLeft = showQuota ? remaining(account.quota, 'gemini', now) : null;
  const claudeLeft = showQuota ? remaining(account.quota, 'claude', now) : null;
  const reminder = renewalReminder(account.subscription, now);

  return (
    <li className={`account-card${located ? ' is-located' : ''}`} data-account={account.email}>
      <div className="account-card__head">
        <Avatar email={account.email} size={32} />
        <div className="account-card__who">
          <span className="account-card__email">{account.email}</span>
          <span className="account-card__meta">
            <TierBadge tier={account.tier} />
            {reminder !== null && (
              <span
                className={`account-card__renewal tone-${reminder.tone === 'past' ? 'low' : 'warn'}`}
                title={reminder.detail}
              >
                <Icon name="alert" size={11} />
                {reminder.label}
              </span>
            )}
            <AppInUseTag account={account} />
            {region === 'restricted' && (
              <span className={`account-card__region tone-${REGION_MARK[region].tone}`}>
                {REGION_MARK[region].label}
              </span>
            )}
            <Gemini4Badge support={hasGemini4(account)} />
            {account.alias !== '' && <span className="account-card__alias">别名 {account.alias}</span>}
            {collapsed &&
              FAMILIES.map((family) => (
                <WarmupBadge key={family} state={warmupStateOf(account, family, now)} now={now} />
              ))}
            {collapsed && (
              <span className="account-card__summary">
                {showQuota
                  ? `G ${geminiLeft === null ? '—' : `${String(geminiLeft)}%`} · C ${claudeLeft === null ? '—' : `${String(claudeLeft)}%`}`
                  : HEALTH_TEXT[health]}
              </span>
            )}
          </span>
        </div>
        <GroupPicker account={account} groups={groups} />
        <Button
          variant="ghost"
          small
          aria-label={collapsed ? `展开 ${localPart(account.email)}` : `收起 ${localPart(account.email)}`}
          aria-expanded={!collapsed}
          title={collapsed ? '展开详情' : '收起详情'}
          icon={
            <span className={`account-card__chevron${collapsed ? ' is-collapsed' : ''}`}>
              <Icon name="chevron" size={14} />
            </span>
          }
          onClick={() => {
            setCollapsed((prev) => !prev);
          }}
        />
      </div>

      {!collapsed && (
        <>
          {showQuota ? (
            <Quotas account={account} now={now} />
          ) : (
            <p className="account-card__note">
              <Icon name="alert" size={14} />
              {health === 'region'
                ? RESTRICTED_NOTE
                : health === 'unreachable'
                  ? '网络或代理不可用，无法连接 Google'
                  : verifyUrl
                    ? 'Google 要求先完成账号验证后才能使用，请点击下方「去验证」'
                    : HEALTH_TEXT[health]}
            </p>
          )}
          <AccountQuotaEstimate account={account} />
          {stale && (
            <p className={`account-card__stale${stale.suggestRelogin ? ' is-urgent' : ''}`}>
              <Icon name="alert" size={13} />
              <span>{stale.detail}</span>
            </p>
          )}
          <AppInUseNote account={account} now={now} />
          <AccountTraits account={account} />
          <AccountSubscriptionPanel account={account} now={now} />

          <div className="account-card__actions">
            {confirming ? (
              <>
                <span className="muted">从管家中移除这个账号？</span>
                <Button
                  small
                  onClick={() => {
                    setConfirming(false);
                  }}
                >
                  取消
                </Button>
                <Button
                  small
                  variant="danger"
                  onClick={() => {
                    void remove(account.email);
                  }}
                >
                  移除
                </Button>
              </>
            ) : (
              <>
                <UseInAppButton account={account} />
                <Button
                  small
                  variant="ghost"
                  icon={<Icon name="external" size={13} />}
                  title="在 Google 官方页面查看账号所属国家（需要在浏览器里登录这个账号）"
                  onClick={() => {
                    void openCountryPage(account.email);
                  }}
                >
                  查看所属国家
                </Button>
                <Button
                  small
                  variant="ghost"
                  icon={<Icon name="refresh" size={13} spin={refreshingThis} />}
                  disabled={refreshBusy}
                  onClick={() => {
                    void refreshQuota(true, account.email);
                  }}
                >
                  刷新
                </Button>
                {verifyUrl && (
                  <Button
                    small
                    variant="primary"
                    icon={<Icon name="external" size={13} />}
                    onClick={() => {
                      void getBridge().openUrl(verifyUrl);
                    }}
                  >
                    去验证
                  </Button>
                )}
                {(health === 'login' ||
                  health === 'unreachable' ||
                  account.quota.failure === 'auth_failed' ||
                  stale?.suggestRelogin) && (
                  <Button
                    small
                    variant={
                      health === 'login' || account.quota.failure === 'auth_failed' || stale?.suggestRelogin
                        ? 'primary'
                        : undefined
                    }
                    onClick={() => {
                      openDialog({ kind: 'add-account' });
                    }}
                  >
                    重新登录
                  </Button>
                )}
                <Button
                  small
                  variant="ghost"
                  icon={<Icon name="trash" size={13} />}
                  onClick={() => {
                    setConfirming(true);
                  }}
                >
                  移除
                </Button>
              </>
            )}
          </div>
        </>
      )}
    </li>
  );
}
