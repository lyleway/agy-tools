/**
 * [INPUT]
 * - components/ui/Button::Button (POS: 按钮)
 * - components/ui/Icon::Icon (POS: 图标)
 * - domain/quota::isSpent, selectable (POS: 额度读取与自动选号)
 * - domain/types::Account (POS: 领域类型)
 * - state/accounts::useAccounts (POS: 账号状态)
 * [OUTPUT]
 * - AppInUseTag / AppInUseNote / UseInAppButton: 账号卡片里与 Antigravity 桌面应用有关的部分
 * [POS] 卡片里的 Antigravity 桌面应用部分。标出桌面应用现在使用的账号、它额度用完时的提醒，以及让
 *       桌面应用改用这个账号的按钮；这个应用不能在这里切换时，三者都不出现。
 */

import { isSpent, selectable } from '../../domain/quota';
import type { Account } from '../../domain/types';
import { useAccounts } from '../../state/accounts';
import { Button } from '../ui/Button';
import { Icon } from '../ui/Icon';

/** Whether the Antigravity app is signed in with this account, as the app itself reports it. */
function useUsedByApp(account: Account): boolean {
  return useAccounts((state) => state.snapshot?.app_email === account.email);
}

export function AppInUseTag({ account }: { account: Account }) {
  const used = useUsedByApp(account);
  if (!used) return null;
  return (
    <span className="account-card__app" title="Antigravity 桌面版现在登录的是这个账号">
      Antigravity 使用中
    </span>
  );
}

export function AppInUseNote({ account, now }: { account: Account; now: number }) {
  const used = useUsedByApp(account);
  if (!used || !isSpent(account, now)) return null;
  return (
    <p className="account-card__note">
      <Icon name="alert" size={14} />
      Antigravity 正在使用的这个账号额度已经用完，可以在其他账号上点「让 Antigravity 使用此账号」来换。
    </p>
  );
}

export function UseInAppButton({ account }: { account: Account }) {
  const used = useUsedByApp(account);
  const hasApp = useAccounts((state) => state.snapshot?.app_email !== undefined);
  const switching = useAccounts((state) => state.appSwitching);
  const switchApp = useAccounts((state) => state.switchApp);
  if (!hasApp || used || !selectable(account)) return null;
  return (
    <Button
      small
      variant="ghost"
      icon={<Icon name="rotate" size={13} />}
      busy={switching === account.email}
      disabled={switching !== null}
      title="让 Antigravity 桌面版改用这个账号；改用后它可能会请你确认一次使用条款"
      onClick={() => {
        void switchApp(account.email);
      }}
    >
      让 Antigravity 使用此账号
    </Button>
  );
}
