/**
 * [INPUT]
 * - components/dialogs/CompactionSection::CompactionSection (POS: 上下文压缩设置区)
 * - components/dialogs/MigrationEntry::MigrationEntry (POS: 迁移入口)
 * - components/dialogs/SessionDisplaySection::SessionDisplaySection (POS: 会话显示设置区)
 * - components/dialogs/TerminalCommandsSection::TerminalCommandsSection (POS: 终端命令设置区)
 * - components/ui/Button::Button (POS: 按钮)
 * - components/ui/Dialog::Dialog (POS: 对话框外壳)
 * - components/ui/FlowState::FlowBusy (POS: 流程状态)
 * - state/terminal::useTerminal (POS: 终端设置)
 * - state/ui::useUi (POS: 界面状态)
 * [OUTPUT]
 * - TerminalDialog: 终端设置对话框
 * [POS] 终端设置对话框。把终端里使用 agy管家 的几件事放在一处：终端里的 agy 命令、上下文压缩阈值、
 *       会话里的显示、从 agy-bar 迁移；设置读不出来时说明原因并可重试。
 */

import { useTerminal } from '../../state/terminal';
import { useUi } from '../../state/ui';
import { Button } from '../ui/Button';
import { Dialog } from '../ui/Dialog';
import { FlowBusy } from '../ui/FlowState';
import { CompactionSection } from './CompactionSection';
import { MigrationEntry } from './MigrationEntry';
import { SessionDisplaySection } from './SessionDisplaySection';
import { TerminalCommandsSection } from './TerminalCommandsSection';

export function TerminalDialog({ inert }: { inert: boolean }) {
  const close = useUi((state) => state.close);
  const status = useTerminal((state) => state.status);
  const display = useTerminal((state) => state.display);
  const compaction = useTerminal((state) => state.compaction);
  const failure = useTerminal((state) => state.failure);
  const load = useTerminal((state) => state.load);

  return (
    <Dialog
      title="终端设置"
      inert={inert}
      onClose={close}
      width={540}
      footer={
        <Button variant="primary" onClick={close}>
          完成
        </Button>
      }
    >
      {failure !== '' ? (
        <div className="notice" role="alert">
          <p>没能读取终端设置：{failure}</p>
          <Button small onClick={() => void load()}>
            重试
          </Button>
        </div>
      ) : status === null || display === null || compaction === null ? (
        <FlowBusy text="正在读取…" />
      ) : (
        <>
          <TerminalCommandsSection status={status} />
          <CompactionSection compaction={compaction} />
          <SessionDisplaySection display={display} />
          <MigrationEntry />
        </>
      )}
    </Dialog>
  );
}
