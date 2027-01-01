/**
 * [INPUT]
 * - bridge::getBridge (POS: 后端桥入口)
 * - components/ui/Avatar::Avatar (POS: 账号头像)
 * - components/ui/Gemini4Badge::Gemini4Badge (POS: Gemini 4 Neon, Gemini 4 Carbon 徽标)
 * - components/ui/Icon::Icon (POS: 图标)
 * - components/ui/QuotaBar::QuotaBar (POS: 额度条)
 * - components/ui/TierBadge::TierBadge (POS: 会员等级徽标)
 * - domain/format::localPart, resetLabel (POS: 文案格式化)
 * - domain/gemini4::hasGemini4 (POS: Gemini 4 Neon, Gemini 4 Carbon 支持判定)
 * - domain/subscription::renewalReminder (POS: 账号订阅档案)
 * - domain/quota::bucketPct, FAMILIES, FAMILY_LABEL, familyKeys, HEALTH_TEXT, healthOf, remaining,
 *   selectable, staleReason, toneOf, unlistedWindowNote, verifyUrlOf, WINDOW_LABELS
 *   (POS: 额度读取与自动选号)
 * - domain/types::Account, Family (POS: 领域类型)
 * - domain/warmup::warmupStateOf (POS: 每周额度预热状态)
 * - components/ui/WarmupBadge::WarmupBadge (POS: 预热状态标签)
 * - state/accounts::useAccounts (POS: 账号状态)
 * [OUTPUT]
 * - PopoverAccountCard: 状态栏悬浮卡片里的单个账号卡片
 * [POS] 状态栏账号卡片。悬浮卡片里的一个账号：会员等级、Gemini 4 标记、续费提醒与轮换分组标记，可折叠的
 *       两个家族 5 小时/每周双窗口额度、预热状态与重置倒计时，以及刷新、验证、重新登录入口。
 */

import { useState } from 'react';
import { getBridge } from '../bridge';
import { localPart, resetLabel } from '../domain/format';
import { hasGemini4 } from '../domain/gemini4';
import {
  FAMILIES,
  FAMILY_LABEL,
  HEALTH_TEXT,
  WINDOW_LABELS,
  bucketPct,
  familyKeys,
  healthOf,
  remaining,
  selectable,
  staleReason,
  toneOf,
  unlistedWindowNote,
  verifyUrlOf,
} from '../domain/quota';
import { renewalReminder } from '../domain/subscription';
import type { Account, Family } from '../domain/types';
import { warmupStateOf } from '../domain/warmup';
import { useAccounts } from '../state/accounts';
import { Avatar } from './ui/Avatar';
import { Gemini4Badge } from './ui/Gemini4Badge';
import { Icon } from './ui/Icon';
import { QuotaBar } from './ui/QuotaBar';
import { TierBadge } from './ui/TierBadge';
import { WarmupBadge } from './ui/WarmupBadge';

function PopoverFamilyRow({ account, family, now }: { account: Account; family: Family; now: number }) {
  const keys = familyKeys(family);
  const buckets = [account.quota.buckets?.[keys[0]], account.quota.buckets?.[keys[1]]] as const;

  return (
    <div className="tray-family">
      <div className="tray-family__head">
        {FAMILY_LABEL[family]}
        <WarmupBadge state={warmupStateOf(account, family, now)} now={now} />
      </div>
      <div className="tray-family__windows">
        {([0, 1] as const).map((index) => {
          const bucket = buckets[index];
          const pct = bucketPct(bucket, now);
          const tone = toneOf(pct);
          return (
            <div
              key={keys[index]}
              className="tray-window"
              title={unlistedWindowNote(account.quota, keys[index], now)}
            >
              <div className="tray-window__meta">
                <span className="tray-window__label">{WINDOW_LABELS[index]}</span>
                <span className={`tray-window__pct tone-${tone}`}>
                  {pct === null ? '—' : `${String(pct)}%`}
                </span>
              </div>
              <QuotaBar pct={pct} tone={tone} label={`${FAMILY_LABEL[family]} ${WINDOW_LABELS[index]}额度`} />
              <div className="tray-window__reset">{bucket ? resetLabel(bucket.reset, now) : ''}</div>
            </div>
          );
        })}
      </div>
    </div>
  );
}

export function PopoverAccountCard({
  account,
  isSlot,
  now,
}: {
  account: Account;
  isSlot: boolean;
  now: number;
}) {
  const [collapsed, setCollapsed] = useState(false);
  const health = healthOf(account);
  const stale = staleReason(account.quota);
  const showQuota = health === 'ok' || (health === 'unreachable' && account.quota.buckets !== undefined);
  const geminiLeft = showQuota ? remaining(account.quota, 'gemini', now) : null;
  const claudeLeft = showQuota ? remaining(account.quota, 'claude', now) : null;
  const needsRelogin =
    health === 'login' ||
    health === 'unreachable' ||
    account.quota.failure === 'auth_failed' ||
    stale?.suggestRelogin === true;
  const verifyUrl = verifyUrlOf(account);
  const needsRefresh = stale !== null || health === 'unreachable';
  const refreshState = useAccounts((state) => state.refresh);
  const refreshBusy = refreshState !== null;
  const refreshing =
    refreshState !== null &&
    (refreshState.targetEmail === undefined || refreshState.targetEmail === account.email);
  const group = selectable(account) ? account.rotation_group : null;
  const reminder = renewalReminder(account.subscription, now);

  const noteActions =
    needsRefresh || needsRelogin || verifyUrl ? (
      <div className="tray-note__actions">
        {verifyUrl && (
          <button
            type="button"
            className="tray-relogin"
            onClick={() => {
              void getBridge().openUrl(verifyUrl);
            }}
          >
            去验证
          </button>
        )}
        {needsRefresh && (
          <button
            type="button"
            className="tray-relogin"
            disabled={refreshBusy}
            onClick={() => {
              void useAccounts.getState().refreshQuota(true, account.email);
            }}
          >
            刷新
          </button>
        )}
        {needsRelogin && (
          <button
            type="button"
            className="tray-relogin"
            onClick={() => {
              void (getBridge().showMain?.() ?? Promise.resolve());
            }}
          >
            去重登
          </button>
        )}
      </div>
    ) : null;

  return (
    <div className={`tray-card ${isSlot ? 'tray-card--active' : ''}`}>
      <div className="tray-card__head">
        <Avatar email={account.email} size={24} />
        <div className="tray-card__identity">
          <div className="tray-card__top">
            <span className="tray-card__name" title={account.email}>
              {localPart(account.email)}
            </span>
            {isSlot && <span className="tray-pill tray-pill--active">当前槽位</span>}
            <div className="tray-card__top-actions">
              <button
                type="button"
                className="tray-refresh"
                aria-label={`刷新 ${localPart(account.email)}`}
                title="刷新此账号额度"
                disabled={refreshBusy}
                onClick={() => {
                  void useAccounts.getState().refreshQuota(true, account.email);
                }}
              >
                <Icon name="refresh" size={12} spin={refreshing} />
              </button>
              <button
                type="button"
                className="tray-collapse"
                aria-label={collapsed ? `展开 ${localPart(account.email)}` : `收起 ${localPart(account.email)}`}
                aria-expanded={!collapsed}
                title={collapsed ? '展开详情' : '收起详情'}
                onClick={() => {
                  setCollapsed((prev) => !prev);
                }}
              >
                <span className={`account-card__chevron${collapsed ? ' is-collapsed' : ''}`}>
                  <Icon name="chevron" size={12} />
                </span>
              </button>
            </div>
          </div>
          <div className="tray-card__badges">
            <TierBadge tier={account.tier} />
            <Gemini4Badge support={hasGemini4(account)} />
            {reminder !== null && (
              <span
                className={`tray-renewal tone-${reminder.tone === 'past' ? 'low' : 'warn'}`}
                title={reminder.detail}
              >
                <Icon name="alert" size={10} />
                {reminder.label}
              </span>
            )}
            {group !== null && (
              <span className="tray-rot-pill" title={`轮换分组：${group}`}>
                <Icon name="rotate" size={9} />
                <span className="tray-rot-pill__name">{group}</span>
              </span>
            )}
            {stale && (
              <span
                className={`tray-stale ${stale.suggestRelogin ? 'is-urgent' : ''}`}
                title={stale.detail}
              >
                {stale.badge}
              </span>
            )}
            {collapsed &&
              FAMILIES.map((family) => (
                <WarmupBadge key={family} state={warmupStateOf(account, family, now)} now={now} />
              ))}
            {collapsed && (
              <span className="tray-summary">
                {showQuota
                  ? `G ${geminiLeft === null ? '—' : `${String(geminiLeft)}%`} · C ${claudeLeft === null ? '—' : `${String(claudeLeft)}%`}`
                  : HEALTH_TEXT[health]}
              </span>
            )}
          </div>
        </div>
      </div>

      {!collapsed &&
        (showQuota ? (
          <>
            <div className="tray-card__quotas">
              {FAMILIES.map((family) => (
                <PopoverFamilyRow key={family} account={account} family={family} now={now} />
              ))}
            </div>
            {stale && (
              <div className={`tray-card__note ${stale.suggestRelogin ? 'tray-card__note--warn' : ''}`}>
                <Icon name="alert" size={13} />
                <span>{stale.detail}</span>
                {noteActions}
              </div>
            )}
          </>
        ) : (
          <div className={`tray-card__note ${health === 'pending' ? '' : 'tray-card__note--warn'}`}>
            <Icon name={health === 'pending' ? 'refresh' : 'alert'} size={13} />
            <span>{verifyUrl ? '需先完成 Google 账号验证' : HEALTH_TEXT[health]}</span>
            {noteActions}
          </div>
        ))}
    </div>
  );
}
