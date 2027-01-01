/**
 * [INPUT]
 * - components/ui/Avatar::Avatar (POS: 账号头像)
 * - components/ui/Icon::Icon (POS: 图标)
 * - domain/types::Account (POS: 领域类型)
 * - domain/usage::USAGE_ACCOUNT_WINDOWS, USAGE_ACCOUNT_WINDOW_LABEL, UsageAccount, UsageReport
 *   (POS: 用量报告的数据)
 * - domain/usageAccounts::ACCOUNT_WINDOW_HELP, accountLabel, accountTitle, windowDetail,
 *   windowExact, windowValue (POS: 账号用量的读法)
 * - state/accounts::useAccounts (POS: 账号状态)
 * [OUTPUT]
 * - UsageAccounts: 账号用量表
 * [POS] 账号用量。表格按账号列出近 5 小时、7 天、30 天与全部时间的 token；账号名沿用侧栏的头像与
 *       别名，未归因的旧记录放在最后，读屏按列头读出每个数字。
 */

import { localPart } from '../../domain/format';
import type { Account } from '../../domain/types';
import type { UsageAccount, UsageReport } from '../../domain/usage';
import { USAGE_ACCOUNT_WINDOWS, USAGE_ACCOUNT_WINDOW_LABEL } from '../../domain/usage';
import {
  ACCOUNT_WINDOW_HELP,
  accountLabel,
  accountTitle,
  windowDetail,
  windowExact,
  windowValue,
} from '../../domain/usageAccounts';
import { useAccounts } from '../../state/accounts';
import { Avatar } from '../ui/Avatar';
import { Icon } from '../ui/Icon';

const NO_ACCOUNTS: readonly Account[] = [];

function Name({ account, accounts }: { account: UsageAccount; accounts: readonly Account[] }) {
  const name = accountLabel(account.account, accounts);
  return (
    <>
      {account.account === '' ? (
        <span className="usage-account__unknown" aria-hidden="true">
          <Icon name="info" size={13} />
        </span>
      ) : (
        <Avatar email={account.account} size={20} />
      )}
      <span className="usage-account__name">
        <span>{name}</span>
        {account.account !== '' && name !== localPart(account.account) && (
          <span className="usage-account__email">{localPart(account.account)}</span>
        )}
      </span>
    </>
  );
}

function Row({ account, accounts }: { account: UsageAccount; accounts: readonly Account[] }) {
  const unattributed = account.account === '';
  return (
    <tr className={unattributed ? 'usage-account-row is-unattributed' : 'usage-account-row'}>
      <th scope="row" className="usage-account__label" title={accountTitle(account.account, accounts)}>
        <span className="usage-account__identity">
          <Name account={account} accounts={accounts} />
        </span>
      </th>
      {USAGE_ACCOUNT_WINDOWS.map((window) => {
        const usage = account.windows[window];
        const value = windowValue(usage);
        return (
          <td
            key={window}
            className={value === '—' ? 'usage-account__value is-empty' : 'usage-account__value'}
            title={`${USAGE_ACCOUNT_WINDOW_LABEL[window]}：${windowDetail(usage)}`}
            aria-label={`${USAGE_ACCOUNT_WINDOW_LABEL[window]} ${windowExact(usage)}`}
          >
            <span className="usage-account__number">{value}</span>
          </td>
        );
      })}
    </tr>
  );
}

export function UsageAccounts({ report }: { report: UsageReport }) {
  const accounts = useAccounts((state) => state.snapshot?.accounts) ?? NO_ACCOUNTS;
  const rows = report.accounts;
  const hasUnattributed = rows.some((row) => row.account === '');
  const hasAttributed = rows.some((row) => row.account !== '');
  return (
    <section className="usage-card usage-accounts" aria-label="账号用量">
      <header className="usage-card__head">
        <h3 className="usage-card__title">账号用量</h3>
      </header>
      {rows.length === 0 ? (
        <p className="usage-card__empty">还没有按账号记录的用量；以后的会话会在这里按账号分开统计</p>
      ) : (
        <>
          <table className="usage-accounts__table">
            <caption className="usage-accounts__caption">各账号最近 5 小时、7 天、30 天和全部时间的用量</caption>
            <thead>
              <tr>
                <th scope="col" className="usage-accounts__account-head">
                  账号
                </th>
                {USAGE_ACCOUNT_WINDOWS.map((window) => (
                  <th
                    key={window}
                    scope="col"
                    className="usage-accounts__window"
                    title={ACCOUNT_WINDOW_HELP[window]}
                  >
                    {USAGE_ACCOUNT_WINDOW_LABEL[window]}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((account) => (
                <Row key={account.account || 'unattributed'} account={account} accounts={accounts} />
              ))}
            </tbody>
          </table>
          {hasUnattributed && (
            <p className="usage-accounts__note">
              <Icon name="info" size={12} />
              {hasAttributed
                ? `按账号统计从本版本开始，更早的用量列在「${accountLabel('', accounts)}」。`
                : `还没有按账号记录的用量；更早的用量没有账号信息，列在「${accountLabel('', accounts)}」，以后的会话会按账号分开统计。`}
            </p>
          )}
        </>
      )}
      {rows.length > 0 && (
        <p className="usage-accounts__note usage-accounts__note--windows">
          <Icon name="info" size={12} />
          近 5 小时为滚动窗口，不是额度重置周期；各账号当前额度仍在额度栏查看。
        </p>
      )}
    </section>
  );
}
