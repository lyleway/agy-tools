/**
 * [INPUT]
 * - components/dialogs/AboutDialog::AboutDialog (POS: 关于对话框)
 * - components/dialogs/AccountsDialog::AccountsDialog (POS: 账号管理对话框)
 * - components/dialogs/AddAccountDialog::AddAccountDialog (POS: 添加账号对话框)
 * - components/dialogs/ConfirmDialogs::ApplyUpdateDialog, CloseSessionDialog, QuitDialog, SwitchAppDialog (POS: 确认对话框)
 * - components/dialogs/MigrationDialog::MigrationDialog (POS: 迁移对话框)
 * - components/dialogs/NewSessionDialog::NewSessionDialog (POS: 新建会话对话框)
 * - components/dialogs/ReleaseNotesDialog::ReleaseNotesDialog (POS: 更新内容对话框)
 * - components/dialogs/SwapAccountDialog::SwapAccountDialog (POS: 原地换号对话框)
 * - components/dialogs/TerminalDialog::TerminalDialog (POS: 终端设置对话框)
 * - components/dialogs/UsageDialog::UsageDialog (POS: 用量统计对话框)
 * - state/ui::Dialog, useUi (POS: 界面状态)
 * [OUTPUT]
 * - DialogHost: 对话框宿主
 * [POS] 对话框宿主。把对话框栈渲染成叠放的对话框，只有最上面一个可用。
 */

import { useUi } from '../state/ui';
import type { Dialog } from '../state/ui';
import { AboutDialog } from './dialogs/AboutDialog';
import { AccountsDialog } from './dialogs/AccountsDialog';
import { AddAccountDialog } from './dialogs/AddAccountDialog';
import {
  ApplyUpdateDialog,
  CloseSessionDialog,
  QuitDialog,
  SwitchAppDialog,
} from './dialogs/ConfirmDialogs';
import { MigrationDialog } from './dialogs/MigrationDialog';
import { NewSessionDialog } from './dialogs/NewSessionDialog';
import { ReleaseNotesDialog } from './dialogs/ReleaseNotesDialog';
import { SwapAccountDialog } from './dialogs/SwapAccountDialog';
import { TerminalDialog } from './dialogs/TerminalDialog';
import { UsageDialog } from './dialogs/UsageDialog';

function Entry({ dialog, inert }: { dialog: Dialog; inert: boolean }) {
  switch (dialog.kind) {
    case 'new-session':
      return <NewSessionDialog preset={dialog.preset} inert={inert} />;
    case 'swap-account':
      return <SwapAccountDialog sessionId={dialog.sessionId} inert={inert} />;
    case 'accounts':
      return <AccountsDialog inert={inert} />;
    case 'add-account':
      return <AddAccountDialog inert={inert} />;
    case 'terminal':
      return <TerminalDialog inert={inert} />;
    case 'usage':
      return <UsageDialog inert={inert} />;
    case 'migration':
      return <MigrationDialog inert={inert} />;
    case 'about':
      return <AboutDialog inert={inert} />;
    case 'close-session':
      return <CloseSessionDialog id={dialog.id} inert={inert} />;
    case 'switch-app':
      return <SwitchAppDialog email={dialog.email} inert={inert} />;
    case 'quit':
      return <QuitDialog inert={inert} />;
    case 'apply-update':
      return <ApplyUpdateDialog inert={inert} />;
    case 'release-notes':
      return <ReleaseNotesDialog update={dialog.update} inert={inert} />;
  }
}

/** The open dialogs, stacked; only the top one can be used. */
export function DialogHost() {
  const dialogs = useUi((state) => state.dialogs);
  return (
    <>
      {dialogs.map((dialog, index) => (
        <Entry
          key={`${String(index)}-${dialog.kind}`}
          dialog={dialog}
          inert={index < dialogs.length - 1}
        />
      ))}
    </>
  );
}
