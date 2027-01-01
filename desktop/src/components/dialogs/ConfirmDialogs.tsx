/**
 * [INPUT]
 * - components/ui/Button::Button (POS: 按钮)
 * - components/ui/Dialog::Dialog (POS: 对话框外壳)
 * - domain/session::conversationOf (POS: 会话状态语义)
 * - domain/types::Session (POS: 领域类型)
 * - state/accounts::useAccounts (POS: 账号状态)
 * - state/commands::applyUpdateNow, quitNow (POS: 用户命令)
 * - state/sessions::isAlive, useSessions (POS: 会话状态)
 * - state/ui::useUi (POS: 界面状态)
 * [OUTPUT]
 * - CloseSessionDialog / DeleteSessionDialog / SwitchAppDialog / QuitDialog / ApplyUpdateDialog: 确认对话框
 * [POS] 确认对话框。结束会话、让正在运行的 Antigravity 退出并改用另一个账号、退出应用与重启更新前的确认，
 *       并在退出/重启前勾选下次启动时自动续聊的运行中会话。
 */

import { useState } from 'react';
import { conversationOf } from '../../domain/session';
import type { Session } from '../../domain/types';
import { useAccounts } from '../../state/accounts';
import { applyUpdateNow, quitNow } from '../../state/commands';
import { useSessions, isAlive } from '../../state/sessions';
import { useUi } from '../../state/ui';
import { Button } from '../ui/Button';
import { Dialog } from '../ui/Dialog';

export function CloseSessionDialog({ id, inert }: { id: string; inert: boolean }) {
  const close = useUi((state) => state.close);
  const title = useSessions((state) => state.sessions.find((session) => session.id === id)?.title);
  return (
    <Dialog
      title="结束这个会话？"
      inert={inert}
      onClose={close}
      width={440}
      footer={
        <>
          <Button onClick={close}>取消</Button>
          <Button
            variant="danger"
            data-autofocus
            onClick={() => {
              useSessions.getState().close(id);
              close();
            }}
          >
            结束会话
          </Button>
        </>
      }
    >
      <p className="muted">
        「{title ?? '会话'}」还在运行。结束后，里面正在进行的任务会中断。
      </p>
    </Dialog>
  );
}

export function DeleteSessionDialog({ id, inert }: { id: string; inert: boolean }) {
  const close = useUi((state) => state.close);
  const session = useSessions((state) => state.sessions.find((item) => item.id === id));
  const [busy, setBusy] = useState(false);
  const title = session ? session.title : '会话';
  const hasConversation = session !== undefined && conversationOf(session) !== '';
  return (
    <Dialog
      title="删除这个会话？"
      inert={inert}
      onClose={close}
      width={460}
      footer={
        <>
          <Button onClick={close}>取消</Button>
          <Button
            variant="danger"
            busy={busy}
            data-autofocus
            onClick={() => {
              setBusy(true);
              void useSessions
                .getState()
                .delete(id)
                .then((done) => {
                  setBusy(false);
                  if (done) close();
                });
            }}
          >
            删除会话
          </Button>
        </>
      }
    >
      <p>
        {hasConversation
          ? `「${title}」会从列表移除，并删除本地 agy 对话记录、转录和用量归属记录，无法恢复。`
          : `「${title}」还没有开始对话，只会移除列表里的标签。`}
      </p>
      {hasConversation && <p className="muted">如果会话还在运行，会先停止它。</p>}
    </Dialog>
  );
}

export function SwitchAppDialog({ email, inert }: { email: string; inert: boolean }) {
  const close = useUi((state) => state.close);
  return (
    <Dialog
      title="让 Antigravity 改用这个账号？"
      inert={inert}
      onClose={close}
      width={460}
      footer={
        <>
          <Button onClick={close}>取消</Button>
          <Button
            variant="primary"
            data-autofocus
            onClick={() => {
              close();
              void useAccounts.getState().switchApp(email, true);
            }}
          >
            退出并切换
          </Button>
        </>
      }
    >
      <p>
        要让 Antigravity 改用 <strong>{email}</strong>。
      </p>
      <p className="muted">
        Antigravity 正在运行，需要先退出再重新打开，它正在做的事会被中断。重新打开后，它可能会请你确认一次使用条款。
      </p>
    </Dialog>
  );
}

function useAutoResumeSelection() {
  const sessions = useSessions((state) => state.sessions);
  const [unchecked, setUnchecked] = useState<ReadonlySet<string>>(() => new Set());
  const running = sessions.filter(isAlive);
  const selectedIds = running
    .filter((session) => conversationOf(session) !== '' && !unchecked.has(session.id))
    .map((session) => session.id);
  const toggle = (id: string, checked: boolean) => {
    setUnchecked((current) => {
      const next = new Set(current);
      if (checked) next.delete(id);
      else next.add(id);
      return next;
    });
  };
  return { running, selectedIds, toggle };
}

function AutoResumeChoices({
  sessions,
  selectedIds,
  onToggle,
}: {
  sessions: readonly Session[];
  selectedIds: readonly string[];
  onToggle: (id: string, checked: boolean) => void;
}) {
  if (sessions.length === 0) return null;
  const selected = new Set(selectedIds);
  return (
    <fieldset className="resume-choices">
      <legend className="resume-choices__title">下次启动时自动继续勾选的会话</legend>
      {sessions.map((session) => {
        const resumable = conversationOf(session) !== '';
        const checked = resumable && selected.has(session.id);
        return (
          <label
            key={session.id}
            className={`resume-choice${checked ? ' is-checked' : ''}${resumable ? '' : ' is-disabled'}`}
          >
            <input
              type="checkbox"
              checked={checked}
              disabled={!resumable}
              onChange={(event) => {
                onToggle(session.id, event.target.checked);
              }}
            />
            <span className="resume-choice__text">
              <span className="resume-choice__title">{session.title}</span>
              <span className="resume-choice__meta">
                {resumable ? session.cwd : '对话尚未开始，暂不能自动继续'}
              </span>
            </span>
          </label>
        );
      })}
    </fieldset>
  );
}

export function QuitDialog({ inert }: { inert: boolean }) {
  const close = useUi((state) => state.close);
  const { running, selectedIds, toggle } = useAutoResumeSelection();
  return (
    <Dialog
      title="退出 Agy 管家？"
      inert={inert}
      onClose={close}
      width={460}
      footer={
        <>
          <Button onClick={close}>取消</Button>
          <Button
            variant="danger"
            data-autofocus
            onClick={() => {
              close();
              void quitNow(selectedIds);
            }}
          >
            退出
          </Button>
        </>
      }
    >
      <p className="muted">还有 {running.length} 个会话在运行，退出后它们都会结束。</p>
      <AutoResumeChoices sessions={running} selectedIds={selectedIds} onToggle={toggle} />
    </Dialog>
  );
}

export function ApplyUpdateDialog({ inert }: { inert: boolean }) {
  const close = useUi((state) => state.close);
  const version = useUi((state) => state.updateState?.update.version ?? '');
  const { running, selectedIds, toggle } = useAutoResumeSelection();
  return (
    <Dialog
      title={version !== '' ? `重启并更新到 v${version}？` : '重启并更新？'}
      inert={inert}
      onClose={close}
      width={460}
      footer={
        <>
          <Button onClick={close}>取消</Button>
          <Button
            variant="primary"
            data-autofocus
            onClick={() => {
              close();
              void applyUpdateNow(selectedIds);
            }}
          >
            重启并更新
          </Button>
        </>
      }
    >
      <p className="muted">还有 {running.length} 个会话正在运行，重启应用完成更新后它们会结束。</p>
      <AutoResumeChoices sessions={running} selectedIds={selectedIds} onToggle={toggle} />
    </Dialog>
  );
}
