/**
 * [INPUT]
 * - components/dialogs/AccountCard::AccountCard (POS: 账号卡片)
 * - components/AccountSortToggle::AccountSortToggle (POS: 账号排序切换)
 * - components/dialogs/AppAutoBar::AppAutoBar (POS: 桌面应用自动换号设置条)
 * - components/dialogs/ProxyBar::ProxyBar (POS: 网络代理配置条)
 * - components/ui/Button::Button (POS: 按钮)
 * - components/ui/Dialog::Dialog (POS: 对话框外壳)
 * - components/ui/Gemini4Badge::Gemini4Badge (POS: Gemini 4 Neon, Gemini 4 Carbon 徽标)
 * - components/ui/Icon::Icon (POS: 图标)
 * - domain/format::refreshingLabel (POS: 文案格式化)
 * - domain/gemini4::countGemini4 (POS: Gemini 4 Neon, Gemini 4 Carbon 支持判定)
 * - domain/quota::sortAccounts (POS: 额度读取与自动选号)
 * - domain/rotation::groupNames (POS: 轮换分组)
 * - state/accounts::useAccounts (POS: 账号状态)
 * - state/ui::useUi (POS: 界面状态)
 * - state/useNow::useNow (POS: 当前时间钩子)
 * [OUTPUT]
 * - AccountsDialog: 账号管理对话框
 * [POS] 账号管理对话框。网络代理配置、Antigravity 桌面应用的自动换号设置、有额度的在前（或按周限
 *       重置时间从近到远）的账号卡片列表（可设置各账号的轮换分组）、立即刷新额度（只刷新某一个账号时
 *       页脚点名它，这个按钮不转圈）与添加账号入口。带 focus 打开时会滚动到该账号卡片并短暂高亮。
 */

import { useEffect, useRef, useState } from 'react';
import { refreshingLabel } from '../../domain/format';
import { countGemini4 } from '../../domain/gemini4';
import { sortAccounts } from '../../domain/quota';
import { groupNames } from '../../domain/rotation';
import { useAccounts } from '../../state/accounts';
import { useUi } from '../../state/ui';
import { useNow } from '../../state/useNow';
import { AccountSortToggle } from '../AccountSortToggle';
import { Button } from '../ui/Button';
import { Dialog } from '../ui/Dialog';
import { Gemini4Badge } from '../ui/Gemini4Badge';
import { Icon } from '../ui/Icon';
import { AccountCard } from './AccountCard';
import { AppAutoBar } from './AppAutoBar';
import { ProxyBar } from './ProxyBar';

/** How long the located account card stays highlighted after Account Management opens. */
const LOCATE_HIGHLIGHT_MS = 2600;

export function AccountsDialog({ inert, focus }: { inert: boolean; focus?: string }) {
  const close = useUi((state) => state.close);
  const openDialog = useUi((state) => state.open);
  const accounts = useAccounts((state) => state.snapshot?.accounts ?? []);
  const gemini4Accounts = countGemini4(accounts);
  const groups = groupNames(accounts);
  const refreshing = useAccounts((state) => state.refresh !== null);
  /** Whose quota alone is being refreshed; unset when nothing is, or when every account's is. */
  const refreshTarget = useAccounts((state) => state.refresh?.targetEmail);
  const refreshQuota = useAccounts((state) => state.refreshQuota);
  const accountSort = useUi((state) => state.accountSort);
  const now = useNow(30_000);
  const [located, setLocated] = useState<string | undefined>(focus);
  const list = useRef<HTMLUListElement>(null);
  useEffect(() => {
    if (focus === undefined || focus === '') return;
    const timer = window.setTimeout(() => {
      setLocated(undefined);
    }, LOCATE_HIGHLIGHT_MS);
    return () => {
      window.clearTimeout(timer);
    };
  }, [focus]);
  const sorted = sortAccounts(accounts, null, now, accountSort);
  const locatedIndex =
    located === undefined ? -1 : sorted.findIndex((account) => account.email === located);
  useEffect(() => {
    if (located === undefined || locatedIndex < 0) return;
    const card = Array.from(list.current?.children ?? []).find(
      (node): node is HTMLElement => node instanceof HTMLElement && node.dataset.account === located,
    );
    if (!card) return;
    const media = (window as Partial<Pick<Window, 'matchMedia'>>).matchMedia;
    const reduced = media?.('(prefers-reduced-motion: reduce)').matches ?? false;
    card.scrollIntoView({ block: 'start', behavior: reduced ? 'auto' : 'smooth' });
  }, [located, locatedIndex]);

  return (
    <Dialog
      title="账号管理"
      inert={inert}
      onClose={close}
      width={680}
      footer={
        <>
          <span className="dialog__foot-note">
            {refreshTarget === undefined ? '额度会在后台自动更新' : refreshingLabel(refreshTarget)}
          </span>
          <Button
            disabled={refreshing}
            busy={refreshing && refreshTarget === undefined}
            icon={<Icon name="refresh" />}
            onClick={() => void refreshQuota(true)}
          >
            立即刷新
          </Button>
          <Button variant="primary" data-autofocus onClick={close}>
            完成
          </Button>
        </>
      }
    >
      <div className="accounts-intro">
        <div>
          <p className="muted">
            给账号设置轮换分组：同一分组的账号，会在自动轮换的会话额度用完时依次接替；没有分组的账号不参与轮换。固定账号的会话不受影响。
          </p>
          {accounts.length > 0 && (
            <p className="accounts-intro__count">
              共 {accounts.length} 个账号
              {gemini4Accounts > 0 && (
                <Gemini4Badge
                  support
                  label={`${String(gemini4Accounts)} 个支持 Gemini 4 Neon, Gemini 4 Carbon`}
                />
              )}
              <AccountSortToggle />
            </p>
          )}
        </div>
        <Button
          variant="primary"
          icon={<Icon name="plus" />}
          onClick={() => {
            openDialog({ kind: 'add-account' });
          }}
        >
          添加账号
        </Button>
      </div>
      <ProxyBar />
      <AppAutoBar />
      {accounts.length === 0 ? (
        <p className="notice">还没有账号。点「添加账号」，用浏览器登录一次 Google 账号即可。</p>
      ) : (
        <ul className="account-cards" ref={list}>
          {sorted.map((account) => (
            <AccountCard
              key={account.email}
              account={account}
              groups={groups}
              now={now}
              located={account.email === located}
            />
          ))}
        </ul>
      )}
    </Dialog>
  );
}
