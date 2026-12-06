/**
 * [INPUT]
 * - bridge::getBridge (POS: 后端桥入口)
 * - components/ui/Button::Button (POS: 按钮)
 * - components/ui/Dialog::Dialog (POS: 对话框外壳)
 * - state/accounts::useAccounts (POS: 账号状态)
 * - state/commands::applyUpdateNow (POS: 应用更新命令)
 * - state/sessions::isAlive, useSessions (POS: 会话状态)
 * - state/ui::useUi (POS: 界面状态)
 * [OUTPUT]
 * - CloseSessionDialog / SwitchAppDialog / QuitDialog / ApplyUpdateDialog: 确认对话框
 * [POS] 确认对话框。结束会话、让正在运行的 Antigravity 退出并改用另一个账号、退出应用与重启更新前的确认。
 */

import { getBridge } from '../../bridge';
import { useAccounts } from '../../state/accounts';
import { applyUpdateNow } from '../../state/commands';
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

export function QuitDialog({ inert }: { inert: boolean }) {
  const close = useUi((state) => state.close);
  const running = useSessions((state) => state.sessions.filter(isAlive).length);
  return (
    <Dialog
      title="退出 Agy 管家？"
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
              void getBridge().quit();
            }}
          >
            退出
          </Button>
        </>
      }
    >
      <p className="muted">还有 {running} 个会话在运行，退出后它们都会结束。</p>
    </Dialog>
  );
}

export function ApplyUpdateDialog({ inert }: { inert: boolean }) {
  const close = useUi((state) => state.close);
  const version = useUi((state) => state.updateState?.update.version ?? '');
  const running = useSessions((state) => state.sessions.filter(isAlive).length);
  return (
    <Dialog
      title={version !== '' ? `重启并更新到 v${version}？` : '重启并更新？'}
      inert={inert}
      onClose={close}
      width={440}
      footer={
        <>
          <Button onClick={close}>取消</Button>
          <Button
            variant="primary"
            data-autofocus
            onClick={() => {
              close();
              void applyUpdateNow();
            }}
          >
            重启并更新
          </Button>
        </>
      }
    >
      <p className="muted">还有 {running} 个会话正在运行，重启应用完成更新后它们会结束。</p>
    </Dialog>
  );
}
