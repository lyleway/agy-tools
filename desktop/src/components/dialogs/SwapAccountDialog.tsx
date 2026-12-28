/**
 * [INPUT]
 * - components/ui/Button::Button (POS: 按钮)
 * - components/ui/Dialog::Dialog (POS: 对话框外壳)
 * - domain/catalog::modelName (POS: 账号模型清单判定)
 * - domain/format::localPart (POS: 文案格式化)
 * - domain/modelChoices::canStartOn (POS: 新会话候选与模型选项)
 * - domain/quota::FAMILIES, FAMILY_SHORT_LABEL, familyOf, healthOf, remaining, selectable,
 *   sortAccounts (POS: 额度读取与自动选号)
 * - domain/types::Account, Session (POS: 领域类型)
 * - state/accounts::useAccounts (POS: 账号状态)
 * - state/sessions::useSessions (POS: 会话状态)
 * - state/ui::errorMessage, useUi (POS: 界面状态)
 * - state/useNow::useNow (POS: 当前时间钩子)
 * [OUTPUT]
 * - SwapAccountDialog: 运行中会话原地换号对话框
 * [POS] 原地换号对话框。列出可切换的账号（当前账号、不可用、不支持当前模型时禁用），选择后让监管器在同一
 *       终端和会话里换号并续接原对话，不新建会话、不重开终端。
 */

import { useState } from 'react';
import { getBridge } from '../../bridge';
import { modelName } from '../../domain/catalog';
import { localPart } from '../../domain/format';
import { canStartOn } from '../../domain/modelChoices';
import {
  FAMILIES,
  FAMILY_SHORT_LABEL,
  HEALTH_TEXT,
  familyOf,
  healthOf,
  remaining,
  selectable,
  sortAccounts,
} from '../../domain/quota';
import type { Account } from '../../domain/types';
import { useAccounts } from '../../state/accounts';
import { currentAccount } from '../../domain/session';
import { useSessions } from '../../state/sessions';
import { errorMessage, useUi } from '../../state/ui';
import { useNow } from '../../state/useNow';
import { Button } from '../ui/Button';
import { Dialog } from '../ui/Dialog';

const NO_ACCOUNTS: readonly Account[] = [];

function quotaText(account: Account, now: number): string {
  return FAMILIES.map((family) => {
    const pct = remaining(account.quota, family, now);
    return `${FAMILY_SHORT_LABEL[family]} ${pct === null ? '—' : `${String(pct)}%`}`;
  }).join(' · ');
}

function troubleOf(account: Account, sessionModel: string, current: string): string {
  if (account.email === current) return '当前正在使用';
  if (!selectable(account)) {
    const health = healthOf(account);
    return health === 'ok' ? '当前不可用' : HEALTH_TEXT[health];
  }
  if (!canStartOn(account, sessionModel, true)) return '不支持当前会话的模型';
  return '';
}

export function SwapAccountDialog({ sessionId, inert }: { sessionId: string; inert: boolean }) {
  const session = useSessions((state) => state.sessions.find((item) => item.id === sessionId));
  const accounts = useAccounts((state) => state.snapshot?.accounts) ?? NO_ACCOUNTS;
  const notify = useUi((state) => state.notify);
  const close = useUi((state) => state.close);
  const accountSort = useUi((state) => state.accountSort);
  const now = useNow(60_000);
  const [choice, setChoice] = useState('');
  const [busy, setBusy] = useState(false);

  if (session === undefined) return null;
  const current = currentAccount(session);
  const family = familyOf(session.model);
  const ordered = sortAccounts(accounts, family, now, accountSort);
  const usable = ordered.filter((account) => troubleOf(account, session.model, current) === '');
  const selected = usable.some((account) => account.email === choice);

  const submit = async () => {
    if (!selected || busy) return;
    setBusy(true);
    try {
      await getBridge().swapSession(session.id, choice);
      close();
    } catch (error) {
      notify(errorMessage(error), 'error');
      setBusy(false);
    }
  };

  return (
    <Dialog
      title="换个账号（原地续接）"
      inert={inert}
      dismissible={!busy}
      onClose={close}
      width={540}
      footer={
        <>
          <Button onClick={close} disabled={busy}>
            取消
          </Button>
          <Button
            variant="primary"
            disabled={!selected}
            busy={busy}
            onClick={() => void submit()}
          >
            切换账号
          </Button>
        </>
      }
    >
      <p className="muted">
        选一个账号，当前终端和对话会在原地续接，不会新建会话。当前模型：
        {session.model === '' ? '默认模型' : (modelName(accounts, session.model) ?? session.model)}
      </p>
      <div className="choices" role="radiogroup" aria-label="切换到哪个账号">
        {ordered.map((account) => {
          const trouble = troubleOf(account, session.model, current);
          const enabled = trouble === '';
          return (
            <button
              key={account.email}
              type="button"
              role="radio"
              aria-checked={choice === account.email}
              disabled={!enabled}
              className={`choice${choice === account.email ? ' is-selected' : ''}`}
              onClick={() => {
                setChoice(account.email);
              }}
            >
              <span className="choice__radio" aria-hidden="true" />
              <span className="choice__text">
                <span className="choice__title">{localPart(account.email)}</span>
                <span className="choice__sub">
                  {trouble !== '' ? trouble : quotaText(account, now)}
                </span>
              </span>
            </button>
          );
        })}
      </div>
    </Dialog>
  );
}
