/**
 * [INPUT]
 * - bridge::getBridge, loadBridge (POS: 后端桥入口)
 * - components/PopoverAccountCard::PopoverAccountCard (POS: 状态栏账号卡片)
 * - components/ui/Button::Button (POS: 按钮)
 * - components/ui/Icon::Icon (POS: 图标)
 * - domain/format::ageLabel, localPart, refreshingLabel (POS: 文案格式化)
 * - domain/quota::orderByQuota (POS: 额度读取与自动选号)
 * - domain/updateCheck::ReleaseUpdate (POS: 更新检查的数据与节奏)
 * - state/accounts::isWindowActive, useAccounts (POS: 账号状态)
 * - state/prefs::loadDefaultProxy (POS: 本地偏好)
 * - state/ui::useUi (POS: 界面状态)
 * [OUTPUT]
 * - TrayPopover: 状态栏悬浮卡片视图
 * [POS] 状态栏悬浮卡片。打开时同步本地默认代理，展示当前槽位与各账号卡片（有额度的在前；会员等级、
 *       Gemini 4 标记、双窗口额度），并提供刷新、更新跳转与打开主窗口入口。
 */

import { useEffect, useState } from 'react';
import { getBridge, loadBridge } from '../bridge';
import { ageLabel, localPart, refreshingLabel } from '../domain/format';
import { orderByQuota } from '../domain/quota';
import type { ReleaseUpdate } from '../domain/updateCheck';
import { isWindowActive, useAccounts } from '../state/accounts';
import { loadDefaultProxy } from '../state/prefs';
import { useUi } from '../state/ui';
import { PopoverAccountCard } from './PopoverAccountCard';
import { Button } from './ui/Button';
import { Icon } from './ui/Icon';

const TICK_MS = 30_000;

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
      ? refreshingLabel(refresh.targetEmail)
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
          orderByQuota(accounts, null, now).map((account) => (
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
