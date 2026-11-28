/**
 * [INPUT]
 * - components/dialogs/AccountCard::AccountCard (POS: 账号卡片)
 * - components/dialogs/DefaultProxyBar::DefaultProxyBar (POS: 默认代理配置条)
 * - components/ui/Button::Button (POS: 按钮)
 * - components/ui/Dialog::Dialog (POS: 对话框外壳)
 * - components/ui/Gemini4Badge::Gemini4Badge (POS: Gemini 4 徽标)
 * - components/ui/Icon::Icon (POS: 图标)
 * - domain/gemini4::countGemini4 (POS: Gemini 4 支持判定)
 * - domain/quota::orderByQuota (POS: 额度读取与自动选号)
 * - domain/region::latestEgressRegion (POS: 账号地区)
 * - state/accounts::useAccounts (POS: 账号状态)
 * - state/ui::useUi (POS: 界面状态)
 * - state/useNow::useNow (POS: 当前时间钩子)
 * [OUTPUT]
 * - AccountsDialog: 账号管理对话框
 * [POS] 账号管理对话框。默认代理配置、有额度的在前的账号卡片列表、立即刷新额度与添加账号入口。
 */

import { countGemini4 } from '../../domain/gemini4';
import { orderByQuota } from '../../domain/quota';
import { latestEgressRegion } from '../../domain/region';
import { useAccounts } from '../../state/accounts';
import { useUi } from '../../state/ui';
import { useNow } from '../../state/useNow';
import { Button } from '../ui/Button';
import { Dialog } from '../ui/Dialog';
import { Gemini4Badge } from '../ui/Gemini4Badge';
import { Icon } from '../ui/Icon';
import { AccountCard } from './AccountCard';
import { DefaultProxyBar } from './DefaultProxyBar';

export function AccountsDialog({ inert }: { inert: boolean }) {
  const close = useUi((state) => state.close);
  const openDialog = useUi((state) => state.open);
  const accounts = useAccounts((state) => state.snapshot?.accounts ?? []);
  const gemini4Accounts = countGemini4(accounts);
  const egressRegion = latestEgressRegion(accounts);
  const refreshing = useAccounts((state) => state.refresh !== null);
  const refreshQuota = useAccounts((state) => state.refreshQuota);
  const now = useNow(30_000);

  return (
    <Dialog
      title="账号管理"
      inert={inert}
      onClose={close}
      width={680}
      footer={
        <>
          <span className="dialog__foot-note">额度会在后台自动更新</span>
          <Button
            busy={refreshing}
            icon={<Icon name="refresh" />}
            onClick={() => void refreshQuota(true)}
          >
            立即刷新
          </Button>
          <Button variant="primary" onClick={close}>
            完成
          </Button>
        </>
      }
    >
      <div className="accounts-intro">
        <div>
          <p className="muted">
            打开「参与自动轮换」的账号，会在自动轮换的会话额度用完时依次接替。固定账号的会话不受影响。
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
              {egressRegion && (
                <span
                  className="accounts-intro__ip"
                  title={`最近一次探测到的当前出口 IP 所在地区（${egressRegion}），非账号所属国家`}
                >
                  出口 IP: {egressRegion}
                </span>
              )}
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
      <DefaultProxyBar />
      {accounts.length === 0 ? (
        <p className="notice">还没有账号。点「添加账号」，用浏览器登录一次 Google 账号即可。</p>
      ) : (
        <ul className="account-cards">
          {orderByQuota(accounts, null, now).map((account) => (
            <AccountCard key={account.email} account={account} now={now} />
          ))}
        </ul>
      )}
    </Dialog>
  );
}
