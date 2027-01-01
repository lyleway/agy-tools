/**
 * [INPUT]
 * - components/AccountRow::AccountRow (POS: 账号行)
 * - components/AccountSortToggle::AccountSortToggle (POS: 账号排序切换)
 * - components/SidePanel::SidePanel (POS: 侧栏外壳)
 * - components/ui/Button::Button (POS: 按钮)
 * - components/ui/Icon::Icon (POS: 图标)
 * - domain/format::ageLabel, refreshingLabel (POS: 文案格式化)
 * - domain/quota::WINDOW_LABELS, healthOf, sortAccounts (POS: 额度读取与自动选号)
 * - domain/session::currentAccount, displayStateOf, isWorking (POS: 会话状态语义)
 * - domain/types::Account (POS: 领域类型)
 * - state/accounts::useAccounts (POS: 账号状态)
 * - state/commands::openAccounts (POS: 用户命令)
 * - state/prefs::QUOTA_WIDTH_DEFAULT, QUOTA_WIDTH_MAX, QUOTA_WIDTH_MIN (POS: 本地偏好)
 * - state/sessions::useSessions (POS: 会话状态)
 * - state/ui::useUi (POS: 界面状态)
 * - state/useNow::useNow (POS: 当前时间钩子)
 * [OUTPUT]
 * - AccountsPanel: 额度栏
 * [POS] 额度栏。右侧「额度」栏：标题与工具（按周限排序、刷新额度、账号管理），
 *       按有额度的在前（或按周限重置时间从近到远）列出两个家族的额度详情与数据新鲜度；可收起成图标条、
 *       拖拽或按键调宽并收起时提示刷新进行中；没有账号时引导添加。
 */

import { ageLabel, refreshingLabel } from '../domain/format';
import { WINDOW_LABELS, healthOf, sortAccounts } from '../domain/quota';
import { currentAccount, displayStateOf, isWorking } from '../domain/session';
import type { Account } from '../domain/types';
import { useAccounts } from '../state/accounts';
import { openAccounts } from '../state/commands';
import { QUOTA_WIDTH_DEFAULT, QUOTA_WIDTH_MAX, QUOTA_WIDTH_MIN } from '../state/prefs';
import { useSessions } from '../state/sessions';
import { useNow } from '../state/useNow';
import { useUi } from '../state/ui';
import { AccountRow } from './AccountRow';
import { AccountSortToggle } from './AccountSortToggle';
import { SidePanel } from './SidePanel';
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

interface AccountsPanelProps {
  width?: number;
  collapsed?: boolean;
  onToggle?: () => void;
  onResize?: (width: number) => void;
  onResizeEnd?: (width: number) => void;
  onDraggingChange?: (dragging: boolean) => void;
}

export function AccountsPanel({
  width = QUOTA_WIDTH_DEFAULT,
  collapsed = false,
  onToggle,
  onResize,
  onResizeEnd,
  onDraggingChange,
}: AccountsPanelProps) {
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
  const accounts = snapshot?.accounts ?? [];
  const activeSession = sessions.find((session) => session.id === activeId);
  const activeAccount = activeSession ? currentAccount(activeSession) : '';
  const busyAccounts = new Set(
    sessions
      .filter((session) => isWorking(displayStateOf(session)))
      .map((session) => currentAccount(session))
      .filter((email) => email !== ''),
  );
  const hasAccounts = accounts.length > 0;
  const tools = (
    <>
      {hasAccounts && <AccountSortToggle compact />}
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
      <Button
        variant="ghost"
        small
        onClick={() => {
          openAccounts();
        }}
      >
        管理
      </Button>
    </>
  );

  return (
    <SidePanel
      side="right"
      title="额度"
      width={width}
      minWidth={QUOTA_WIDTH_MIN}
      maxWidth={QUOTA_WIDTH_MAX}
      collapsed={collapsed}
      onToggle={onToggle}
      onResize={onResize}
      onResizeEnd={onResizeEnd}
      onDraggingChange={onDraggingChange}
      tools={tools}
      activity={refreshing}
    >
      {!hasAccounts ? (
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
        <>
          <div className="account-scroll">
            {accounts.some((account) => healthOf(account) === 'ok') && <WindowHeads />}
            <ul className="account-list">
              {sortAccounts(accounts, null, now, accountSort).map((account) => (
                <AccountRow
                  key={account.email}
                  account={account}
                  now={now}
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
      )}
    </SidePanel>
  );
}
