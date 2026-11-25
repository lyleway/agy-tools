/**
 * [INPUT]
 * - bridge::getBridge, loadBridge (POS: 后端桥入口)
 * - components/ui/Avatar::Avatar (POS: 账号头像)
 * - components/ui/Button::Button (POS: 按钮)
 * - components/ui/Gemini4Badge::Gemini4Badge (POS: Gemini 4 徽标)
 * - components/ui/Icon::Icon (POS: 图标)
 * - components/ui/QuotaBar::QuotaBar (POS: 额度条)
 * - components/ui/TierBadge::TierBadge (POS: 会员等级徽标)
 * - domain/format::ageLabel, localPart, resetLabel (POS: 文案格式化)
 * - domain/gemini4::hasGemini4 (POS: Gemini 4 支持判定)
 * - domain/quota::bucketPct, FAMILIES, FAMILY_LABEL, familyKeys, HEALTH_TEXT, healthOf, toneOf,
 *   WINDOW_LABELS (POS: 额度读取与自动选号)
 * - domain/types::Account, Family (POS: 领域类型)
 * - domain/updateCheck::ReleaseUpdate (POS: 更新检查)
 * - state/accounts::isWindowActive, useAccounts (POS: 账号状态)
 * - state/prefs::loadDefaultProxy (POS: 本地偏好)
 * - state/ui::useUi (POS: 界面状态)
 * [OUTPUT]
 * - TrayPopover: 状态栏悬浮卡片视图
 * [POS] 状态栏悬浮卡片。打开时同步本地默认代理，展示当前槽位、各账号会员等级、Gemini 4 标记以及 5 小时/每周双窗口额度进度条与重置倒计时。
 */

import { useEffect, useState } from 'react';
import { getBridge, loadBridge } from '../bridge';
import { ageLabel, localPart, resetLabel } from '../domain/format';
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
  staleReason,
  toneOf,
} from '../domain/quota';
import type { Account, Family } from '../domain/types';
import type { ReleaseUpdate } from '../domain/updateCheck';
import { isWindowActive, useAccounts } from '../state/accounts';
import { loadDefaultProxy } from '../state/prefs';
import { useUi } from '../state/ui';
import { Avatar } from './ui/Avatar';
import { Button } from './ui/Button';
import { Gemini4Badge } from './ui/Gemini4Badge';
import { Icon } from './ui/Icon';
import { QuotaBar } from './ui/QuotaBar';
import { TierBadge } from './ui/TierBadge';

const TICK_MS = 30_000;

function PopoverFamilyRow({ account, family, now }: { account: Account; family: Family; now: number }) {
  const keys = familyKeys(family);
  const buckets = [account.quota.buckets?.[keys[0]], account.quota.buckets?.[keys[1]]] as const;

  return (
    <div className="tray-family">
      <div className="tray-family__head">{FAMILY_LABEL[family]}</div>
      <div className="tray-family__windows">
        {([0, 1] as const).map((index) => {
          const bucket = buckets[index];
          const pct = bucketPct(bucket, now);
          const tone = toneOf(pct);
          return (
            <div key={keys[index]} className="tray-window">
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

function PopoverAccountCard({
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
  const verifyUrl = health === 'unavailable' ? account.quota.verify_url : undefined;
  const needsRefresh = stale !== null || health === 'unreachable';
  const refreshState = useAccounts((state) => state.refresh);
  const refreshBusy = refreshState !== null;
  const refreshing =
    refreshState !== null &&
    (refreshState.targetEmail === undefined || refreshState.targetEmail === account.email);
  const inRotation =
    account.in_rotation && health !== 'login' && health !== 'region' && health !== 'unavailable';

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
            {inRotation && <span className="tray-rot-pill">自动轮换</span>}
            {stale && (
              <span
                className={`tray-stale ${stale.suggestRelogin ? 'is-urgent' : ''}`}
                title={stale.detail}
              >
                {stale.badge}
              </span>
            )}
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

export function TrayPopover() {
  const snapshot = useAccounts((state) => state.snapshot);
  const refresh = useAccounts((state) => state.refresh);
  const refreshedAt = useAccounts((state) => state.refreshedAt);
  const [ready, setReady] = useState(false);
  const [now, setNow] = useState(() => Date.now());
  const [update, setUpdate] = useState<ReleaseUpdate | null>(null);

  useEffect(() => {
    let stopRefresh: (() => void) | undefined;
    let stopSync: (() => void) | undefined;
    const alive = { current: true };
    let loaded = false;

    const refreshIfActive = () => {
      if (alive.current && loaded && isWindowActive()) {
        void useAccounts.getState().refreshQuota(false);
      }
    };
    const onVisibilityChange = () => {
      if (!document.hidden) refreshIfActive();
    };

    window.addEventListener('focus', refreshIfActive);
    document.addEventListener('visibilitychange', onVisibilityChange);

    void loadBridge().then(async (bridge) => {
      stopRefresh = bridge.onRefresh((event) => {
        useAccounts.getState().handleRefresh(event);
      });
      stopSync = bridge.onTraySync?.(() => {
        void useAccounts.getState().reload();
      });
      await bridge.setDefaultProxy(loadDefaultProxy()).catch(() => undefined);
      await useAccounts.getState().reload();
      if (!alive.current) return;
      loaded = true;
      setReady(true);
      refreshIfActive();
      if (!import.meta.env.VITEST) {
        void getBridge()
          .checkUpdate()
          .then((next) => {
            if (alive.current && next) setUpdate(next);
          })
          .catch(() => undefined);
      }
    });

    const timer = setInterval(() => {
      if (!document.hidden) setNow(Date.now());
    }, TICK_MS);

    return () => {
      alive.current = false;
      clearInterval(timer);
      window.removeEventListener('focus', refreshIfActive);
      document.removeEventListener('visibilitychange', onVisibilityChange);
      stopRefresh?.();
      stopSync?.();
    };
  }, []);

  const accounts = snapshot?.accounts ?? [];
  const slotEmail = snapshot?.slot_email ?? null;
  const busy = refresh !== null;
  const allSpinning = refresh !== null && refresh.targetEmail === undefined;
  const checkedAt = Math.max(0, ...accounts.map((account) => account.quota.checked_at ?? 0));
  const freshLabel =
    refresh?.targetEmail !== undefined
      ? `正在刷新 ${localPart(refresh.targetEmail)}…`
      : busy && refresh.total > 0
        ? `正在刷新 ${String(refresh.position)}/${String(refresh.total)}…`
        : busy
          ? '正在刷新额度…'
          : checkedAt > 0
            ? `额度更新于 ${ageLabel(Math.max(0, now / 1000 - checkedAt))}`
            : refreshedAt > 0
              ? `额度更新于 ${ageLabel(Math.max(0, (now - refreshedAt) / 1000))}`
              : '等待刷新';

  return (
    <div className="tray-popover">
      <header className="tray-header" data-tauri-drag-region>
        <div className="tray-header__title">
          <span className="tray-header__brand">Agy 管家</span>
          <span className="tray-header__slot">
            {slotEmail ? `槽位：${localPart(slotEmail)}` : '未登录'}
          </span>
        </div>
        <div className="tray-header__actions">
          <Button
            variant="ghost"
            small
            title="刷新全部额度"
            aria-label="刷新额度"
            disabled={busy}
            icon={<Icon name="refresh" size={14} spin={allSpinning} />}
            onClick={() => {
              void useAccounts.getState().refreshQuota(true);
            }}
          />
          <Button
            variant="ghost"
            small
            title="打开主窗口"
            aria-label="打开主窗口"
            icon={<Icon name="external" size={14} />}
            onClick={() => {
              void (getBridge().showMain?.() ?? Promise.resolve());
            }}
          />
        </div>
      </header>

      <div className="tray-list">
        {!ready ? (
          <div className="tray-empty">正在读取账号信息…</div>
        ) : accounts.length === 0 ? (
          <div className="tray-empty">还没有添加任何账号，请打开主窗口添加。</div>
        ) : (
          accounts.map((account) => (
            <PopoverAccountCard
              key={account.email}
              account={account}
              isSlot={account.email === slotEmail}
              now={now}
            />
          ))
        )}
      </div>

      {update && (
        <button
          type="button"
          className="tray-update"
          onClick={() => {
            void (getBridge().showMain?.() ?? getBridge().openUrl(update.url));
          }}
        >
          <Icon name="spark" size={13} />
          <span>发现新版本 v{update.version} · 前往更新</span>
        </button>
      )}

      <footer className="tray-footer">
        <span className="tray-footer__meta">{freshLabel}</span>
        <div className="tray-footer__actions">
          <Button
            small
            onClick={() => {
              void (getBridge().showMain?.() ?? Promise.resolve());
            }}
          >
            打开主窗口
          </Button>
          <Button
            variant="ghost"
            small
            onClick={() => {
              const ui = useUi.getState();
              ui.setBoot({ phase: 'ready' });
              void getBridge().quit();
            }}
          >
            退出
          </Button>
        </div>
      </footer>
    </div>
  );
}
