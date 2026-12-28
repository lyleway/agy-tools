/**
 * [INPUT]
 * - components/ui/Button::Button (POS: 按钮)
 * - state/accounts::useAccounts (POS: 账号状态)
 * - state/ui::useUi (POS: 界面状态)
 * [OUTPUT]
 * - AccountSortToggle: 账号排序切换按钮
 * [POS] 账号排序切换。在默认的有额度优先顺序与按周限重置时间从近到远排序之间切换，选择会被记住，并即时更新托盘菜单。
 */

import { useAccounts } from '../state/accounts';
import { useUi } from '../state/ui';
import { Button } from './ui/Button';

export function AccountSortToggle({ compact = false }: { compact?: boolean }) {
  const sort = useUi((state) => state.accountSort);
  const setSort = useUi((state) => state.setAccountSort);
  const weekly = sort === 'weekly';
  return (
    <Button
      variant={weekly ? 'primary' : 'ghost'}
      small
      aria-label="按周限时间排序"
      aria-pressed={weekly}
      title={
        weekly
          ? '当前按周限重置时间从近到远排序（点击恢复默认排序）'
          : '按周限（每周额度）重置时间从近到远排序'
      }
      onClick={() => {
        setSort(weekly ? 'quota' : 'weekly');
        useAccounts.getState().syncTray();
      }}
    >
      {compact ? '按周限' : '按周限排序'}
    </Button>
  );
}
