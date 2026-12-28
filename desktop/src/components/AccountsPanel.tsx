/**
 * [INPUT]
 * - components/AccountRow::AccountRow (POS: 账号行)
 * - components/AccountSortToggle::AccountSortToggle (POS: 账号排序切换)
 * - components/ui/Button::Button (POS: 按钮)
 * - components/ui/Icon::Icon (POS: 图标)
 * - domain/format::ageLabel, refreshingLabel (POS: 文案格式化)
 * - domain/quota::WINDOW_LABELS, healthOf, remaining, sortAccounts, toneOf (POS: 额度读取与自动选号)
 * - domain/session::currentAccount, displayStateOf, isWorking (POS: 会话状态语义)
 * - domain/types::Account (POS: 领域类型)
 * - state/accounts::useAccounts (POS: 账号状态)
 * - state/commands::openAccounts (POS: 用户命令)
 * - state/prefs::loadAccountsCollapsed, loadAccountsCompact, saveAccountsCollapsed,
 *   saveAccountsCompact (POS: 本地偏好)
 * - state/sessions::useSessions (POS: 会话状态)
 * - state/ui::useUi (POS: 界面状态)
 * - state/useNow::useNow (POS: 当前时间钩子)
 * [OUTPUT]
 * - AccountsPanel: 账号概览
 * [POS] 账号概览。侧栏底部：默认收起为单行摘要栏，展开后按有额度的在前（或按周限重置时间从近到远）
 *       列出两个家族的额度详情与数据新鲜度，可刷新额度（只刷新某一个账号时页脚点名它，刷新全部的按钮
 *       不转圈）、进入账号管理；没有账号时引导添加。
 */

import { useState } from 'react';
import { ageLabel, refreshingLabel } from '../domain/format';
import { WINDOW_LABELS, healthOf, remaining, sortAccounts, toneOf } from '../domain/quota';
import { currentAccount, displayStateOf, isWorking } from '../domain/session';
import type { Account } from '../domain/types';
import { useAccounts } from '../state/accounts';
import { openAccounts } from '../state/commands';
import {
  loadAccountsCollapsed,
  loadAccountsCompact,
  saveAccountsCollapsed,
  saveAccountsCompact,
} from '../state/prefs';
import { useSessions } from '../state/sessions';
import { useNow } from '../state/useNow';
import { useUi } from '../state/ui';
import { AccountRow } from './AccountRow';
import { AccountSortToggle } from './AccountSortToggle';
import { Button } from './ui/Button';
import { Icon } from './ui/Icon';

/** Names the two windows once for the whole list instead of in every row. */
function WindowHeads() {
  return (
    <div className="quota-grid panel__columns" aria-hidden="true">
      <span />
      {WINDOW_LABELS.map((label) => (
        <span key={label}>{label}</span>
      ))}
    </div>
  );
}

function Freshness({ accounts, now }: { accounts: Account[]; now: number }) {
  const progress = useAccounts((state) => state.refresh);
  if (progress?.targetEmail !== undefined) return <span>{refreshingLabel(progress.targetEmail)}</span>;
  if (progress) {
    const detail = progress.total > 0 ? ` ${String(progress.position)}/${String(progress.total)}` : '';
    return <span>正在更新额度{detail}</span>;
  }
  const checked = Math.max(0, ...accounts.map((account) => account.quota.checked_at ?? 0));
  return <span>{checked > 0 ? `额度更新于 ${ageLabel(now / 1000 - checked)}` : '额度尚未更新'}</span>;
}

function collapsedSummary(accounts: Account[], now: number): string {
  const pcts = accounts
    .filter((account) => healthOf(account) === 'ok')
    .map((account) => remaining(account.quota, null, now))
    .filter((pct): pct is number => pct !== null);
  if (pcts.length === 0) return String(accounts.length);
  return `${String(accounts.length)} · 最低 ${String(Math.min(...pcts))}%`;
}

export function AccountsPanel() {
  const snapshot = useAccounts((state) => state.snapshot);
  const progress = useAccounts((state) => state.refresh);
  const refreshing = progress !== null;
  // The button below asks for every account, so only a refresh of every account spins it.
  const refreshingAll = progress !== null && progress.targetEmail === undefined;
  const refreshQuota = useAccounts((state) => state.refreshQuota);
  const sessions = useSessions((state) => state.sessions);
  const activeId = useSessions((state) => state.activeId);
  const openDialog = useUi((state) => state.open);
  const accountSort = useUi((state) => state.accountSort);
  const now = useNow();
  const [compact, setCompact] = useState(loadAccountsCompact);
  const [collapsed, setCollapsed] = useState(loadAccountsCollapsed);
  const accounts = snapshot?.accounts ?? [];
  const activeSession = sessions.find((session) => session.id === activeId);
  const activeAccount = activeSession ? currentAccount(activeSession) : '';
  const busyAccounts = new Set(
    sessions
      .filter((session) => isWorking(displayStateOf(session)))
      .map((session) => currentAccount(session))
      .filter((email) => email !== ''),
  );
  const toggleCompact = () => {
    setCompact((prev) => {
      const next = !prev;
      saveAccountsCompact(next);
      return next;
    });
  };
  const toggleCollapsed = () => {
    setCollapsed((prev) => {
      const next = !prev;
      saveAccountsCollapsed(next);
      return next;
    });
  };
  const lowestPct = accounts.length > 0 ? collapsedSummary(accounts, now) : '';
  const lowestTone = (() => {
    const pcts = accounts
      .filter((account) => healthOf(account) === 'ok')
      .map((account) => remaining(account.quota, null, now))
      .filter((pct): pct is number => pct !== null);
    return pcts.length > 0 ? toneOf(Math.min(...pcts)) : undefined;
  })();

  return (
    <section
      className={`panel panel--accounts${accounts.length > 0 && collapsed ? ' is-collapsed' : ''}`}
      aria-label="账号"
    >
      <div className="panel__head">
        {accounts.length > 0 ? (
          <button
            type="button"
            className="panel__toggle"
            aria-expanded={!collapsed}
            aria-label={collapsed ? '展开账号面板' : '收起账号面板'}
            onClick={toggleCollapsed}
          >
            <span className={`panel__chevron${collapsed ? '' : ' is-open'}`} aria-hidden="true">
              <Icon name="chevron" size={12} />
            </span>
            <span className="panel__title">账号</span>
            {collapsed && (
              <span className={`panel__summary${lowestTone ? ` tone-${lowestTone}` : ''}`}>
                {progress
                  ? `更新中${progress.total > 0 ? ` ${String(progress.position)}/${String(progress.total)}` : ''}`
                  : lowestPct}
              </span>
            )}
          </button>
        ) : (
          <h3 className="panel__title">账号</h3>
        )}
        <div className="panel__tools">
          {accounts.length > 0 && !collapsed && (
            <>
              <AccountSortToggle compact />
              <Button
                variant="ghost"
                small
                aria-label={compact ? '展开账号详情' : '精简账号信息'}
                onClick={toggleCompact}
              >
                {compact ? '展开' : '精简'}
              </Button>
            </>
          )}
          <Button
            variant="ghost"
            small
            aria-label="刷新额度"
            title="刷新额度"
            disabled={refreshing}
            busy={refreshingAll}
            icon={<Icon name="refresh" size={13} />}
            onClick={() => void refreshQuota(true)}
          />
          <Button variant="ghost" small onClick={openAccounts}>
            管理
          </Button>
        </div>
      </div>
      {accounts.length === 0 ? (
        <div className="panel__empty">
          <p>还没有账号</p>
          <Button
            small
            icon={<Icon name="plus" size={13} />}
            onClick={() => {
              openDialog({ kind: 'add-account' });
            }}
          >
            添加账号
          </Button>
        </div>
      ) : (
        !collapsed && (
          <>
            <div className="account-scroll">
              {!compact && accounts.some((account) => healthOf(account) === 'ok') && <WindowHeads />}
              <ul className="account-list">
                {sortAccounts(accounts, null, now, accountSort).map((account) => (
                  <AccountRow
                    key={account.email}
                    account={account}
                    now={now}
                    compact={compact}
                    active={account.email === activeAccount}
                    busy={busyAccounts.has(account.email)}
                  />
                ))}
              </ul>
            </div>
            <p className="panel__foot">
              <Freshness accounts={accounts} now={now} />
            </p>
          </>
        )
      )}
    </section>
  );
}
