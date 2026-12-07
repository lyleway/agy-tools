/**
 * [INPUT]
 * - components/dialogs/GroupPicker::GroupPicker (POS: 轮换分组选择)
 * - components/dialogs/useAddAccountFlow::AddAccountPhase, useAddAccountFlow (POS: 添加账号流程)
 * - components/ui/Button::Button (POS: 按钮)
 * - components/ui/Dialog::Dialog (POS: 对话框外壳)
 * - components/ui/Icon::Icon (POS: 图标)
 * - components/ui/Spinner::Spinner (POS: 加载指示)
 * - domain/rotation::groupNames (POS: 轮换分组)
 * - state/accounts::accountOf, useAccounts (POS: 账号状态)
 * - state/ui::useUi (POS: 界面状态)
 * - state/useNow::useNow (POS: 当前时间钩子)
 * [OUTPUT]
 * - AddAccountDialog: 添加账号对话框
 * [POS] 添加账号对话框。引导用浏览器登录 Google：展示登录链接、接收授权码并报告结果；新账号可当场选轮换分组。
 */

import { useEffect, useRef, useState } from 'react';
import type { ReactNode } from 'react';
import { groupNames } from '../../domain/rotation';
import { accountOf, useAccounts } from '../../state/accounts';
import { useNow } from '../../state/useNow';
import { useUi } from '../../state/ui';
import { Button } from '../ui/Button';
import { Dialog } from '../ui/Dialog';
import { Icon } from '../ui/Icon';
import { Spinner } from '../ui/Spinner';
import { GroupPicker } from './GroupPicker';
import { useAddAccountFlow } from './useAddAccountFlow';
import type { AddAccountPhase } from './useAddAccountFlow';

function Busy({ text, hint }: { text: string; hint?: string }) {
  return (
    <div className="flow-state">
      <Spinner />
      <p>{text}</p>
      {hint && <p className="faint">{hint}</p>}
    </div>
  );
}

/** The sign-in link for a browser that could not be opened for the user. */
function LinkField({ url }: { url: string }) {
  const notify = useUi((state) => state.notify);
  const copy = () => {
    navigator.clipboard.writeText(url).then(
      () => {
        notify('已复制链接', 'success');
      },
      () => {
        notify('没能复制，请选中链接后手动复制', 'error');
      },
    );
  };
  return (
    <div className="code-entry">
      <input
        className="input input--mono"
        readOnly
        value={url}
        aria-label="登录链接"
        onFocus={(event) => {
          event.currentTarget.select();
        }}
      />
      <Button onClick={copy}>复制链接</Button>
    </div>
  );
}

function footnote(checking: boolean, secondsLeft: number): string {
  if (checking) return '正在验证授权码，通常几秒钟就好。';
  return secondsLeft > 0 ? `请在 ${String(secondsLeft)} 秒内完成` : '时间到了，请重新开始';
}

function SignIn({
  phase,
  onSubmit,
  onReopen,
}: {
  phase: Extract<AddAccountPhase, { kind: 'sign-in' }>;
  onSubmit: (code: string) => void;
  onReopen: () => void;
}) {
  const [code, setCode] = useState('');
  const field = useRef<HTMLInputElement>(null);
  const left = Math.max(0, Math.ceil((phase.deadline - useNow(1000)) / 1000));
  const filled = code.trim() !== '';

  // The code is shown in the browser; whoever comes back can paste without clicking first.
  useEffect(() => {
    field.current?.focus();
  }, []);
  return (
    <form
      className="steps"
      onSubmit={(event) => {
        event.preventDefault();
        if (filled && !phase.checking) onSubmit(code.trim());
      }}
    >
      <ol>
        <li>
          <span>
            {phase.opened
              ? '已在浏览器中打开 Google 登录页。'
              : '没能自动打开浏览器，请复制下面的链接，到浏览器中打开。'}
          </span>
          <Button small variant="ghost" icon={<Icon name="external" size={13} />} onClick={onReopen}>
            重新打开
          </Button>
        </li>
        <li>选择要添加的账号，并点击允许。</li>
        <li>页面会显示一段授权码，复制后粘贴到下面。</li>
      </ol>
      {!phase.opened && <LinkField url={phase.url} />}
      <div className="code-entry">
        <input
          ref={field}
          className="input input--mono"
          value={code}
          disabled={phase.checking}
          spellCheck={false}
          autoComplete="off"
          placeholder="在这里粘贴授权码"
          aria-label="授权码"
          onChange={(event) => {
            setCode(event.target.value);
          }}
        />
        <Button variant="primary" type="submit" disabled={!filled} busy={phase.checking}>
          {phase.checking ? '验证中…' : '确认'}
        </Button>
      </div>
      <p className="faint">{footnote(phase.checking, left)}</p>
    </form>
  );
}

function Outcome({
  tone,
  title,
  detail,
  children,
}: {
  tone: 'good' | 'low';
  title: string;
  detail: string;
  children?: ReactNode;
}) {
  return (
    <div className="flow-state">
      <span className={`flow-state__icon tone-${tone}`}>
        <Icon name={tone === 'good' ? 'check' : 'alert'} size={22} />
      </span>
      <p className="flow-state__title">{title}</p>
      <p className="muted">{detail}</p>
      {children}
    </div>
  );
}

/** A new account is in no group yet; it can be put in one here, or later in the account manager. */
function NewAccountGroup({ email }: { email: string }) {
  const snapshot = useAccounts((state) => state.snapshot);
  const account = accountOf(snapshot, email);
  return account ? <GroupPicker account={account} groups={groupNames(snapshot?.accounts ?? [])} /> : null;
}

export function AddAccountDialog({ inert }: { inert: boolean }) {
  const close = useUi((state) => state.close);
  const { phase, submitCode, reopen, retry } = useAddAccountFlow();

  const footer =
    phase.kind === 'added' ? (
      <Button variant="primary" onClick={close}>
        完成
      </Button>
    ) : phase.kind === 'failed' ? (
      <>
        <Button onClick={close}>关闭</Button>
        <Button variant="primary" onClick={retry}>
          重试
        </Button>
      </>
    ) : (
      <Button onClick={close}>取消</Button>
    );

  return (
    <Dialog title="添加账号" inert={inert} onClose={close} width={500} footer={footer}>
      {phase.kind === 'starting' && <Busy text="正在准备…" />}
      {phase.kind === 'waiting' && (
        <Busy text="正在等待其他操作完成…" hint="有会话正在启动，通常几秒钟后就会继续。" />
      )}
      {phase.kind === 'sign-in' && (
        <SignIn
          phase={phase}
          onSubmit={submitCode}
          onReopen={() => {
            reopen(phase.url);
          }}
        />
      )}
      {phase.kind === 'added' && (
        <Outcome
          tone="good"
          title={`已添加 ${phase.email}`}
          detail={
            phase.isNew
              ? '它还没有加入轮换分组，不会参与自动轮换。可以现在选一个，也可以之后在「账号管理」里设置。'
              : '这个账号的登录信息已经更新。'
          }
        >
          {phase.isNew && <NewAccountGroup email={phase.email} />}
        </Outcome>
      )}
      {phase.kind === 'failed' && <Outcome tone="low" title="没有添加成功" detail={phase.message} />}
    </Dialog>
  );
}
