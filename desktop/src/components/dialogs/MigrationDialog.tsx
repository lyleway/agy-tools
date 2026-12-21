/**
 * [INPUT]
 * - components/dialogs/MigrationOutcome::MigrationDone, MigrationFailed, MigrationUndoneView
 *   (POS: 迁移结局页)
 * - components/dialogs/MigrationPlanView::MigrationPlanView (POS: 迁移计划预览)
 * - components/ui/Button::Button (POS: 按钮)
 * - components/ui/Dialog::Dialog (POS: 对话框外壳)
 * - components/ui/FlowState::FlowBusy (POS: 流程状态)
 * - domain/migration::canStart (POS: 从 agy-bar 迁移)
 * - state/migration::MigrationPhase, useMigration (POS: 从 agy-bar 迁移)
 * - state/ui::useUi (POS: 界面状态)
 * [OUTPUT]
 * - MigrationDialog: 从 agy-bar 迁移对话框
 * [POS] 迁移对话框。先看清再动手：预览迁移会做什么，确认后迁移，做完（或没做成）如实说明，并随时可以
 *       撤销；迁移进行时不能关闭，免得中途被打断。
 */

import { canStart } from '../../domain/migration';
import { useMigration } from '../../state/migration';
import type { MigrationPhase } from '../../state/migration';
import { useUi } from '../../state/ui';
import { Button } from '../ui/Button';
import { Dialog } from '../ui/Dialog';
import { FlowBusy } from '../ui/FlowState';
import { MigrationDone, MigrationFailed, MigrationUndoneView } from './MigrationOutcome';
import { MigrationPlanView } from './MigrationPlanView';

const KEYCHAIN_HINT = '如果 macOS 询问是否允许访问钥匙串，请选择「允许」。';

function Footer({ phase }: { phase: MigrationPhase }) {
  const close = useUi((state) => state.close);
  const begin = useMigration((state) => state.begin);
  const run = useMigration((state) => state.run);
  const undo = useMigration((state) => state.undo);
  const undoButton = (label: string) => (
    <Button
      variant="ghost"
      className="dialog__foot-start"
      onClick={() => {
        void undo();
      }}
    >
      {label}
    </Button>
  );

  switch (phase.kind) {
    case 'loading':
      return <Button onClick={close}>取消</Button>;
    case 'running':
      return (
        <Button variant="primary" busy>
          {phase.doing === 'migrate' ? '迁移中…' : '撤销中…'}
        </Button>
      );
    case 'plan':
      return (
        <>
          {phase.plan.undoable !== '' && undoButton('撤销上次迁移')}
          <Button onClick={close}>{canStart(phase.plan) ? '取消' : '关闭'}</Button>
          {canStart(phase.plan) && (
            <Button
              variant="primary"
              onClick={() => {
                void run();
              }}
            >
              开始迁移
            </Button>
          )}
        </>
      );
    case 'done':
      return (
        <>
          {undoButton('撤销迁移')}
          <Button variant="primary" onClick={close}>
            完成
          </Button>
        </>
      );
    case 'undone':
      return (
        <Button variant="primary" onClick={close}>
          完成
        </Button>
      );
    case 'failed':
      return (
        <>
          {phase.undoable && undoButton('撤销已做的改动')}
          <Button onClick={close}>关闭</Button>
          <Button
            variant="primary"
            onClick={() => {
              void begin();
            }}
          >
            重试
          </Button>
        </>
      );
  }
}

function Body({ phase }: { phase: MigrationPhase }) {
  const accountsOnly = useMigration((state) => state.accountsOnly);
  const choose = useMigration((state) => state.choose);
  switch (phase.kind) {
    case 'loading':
      return <FlowBusy text="正在查看 agy-bar 留下的内容…" />;
    case 'running':
      return (
        <FlowBusy
          text={phase.doing === 'migrate' ? '正在迁移…' : '正在撤销…'}
          hint={phase.keychain ? KEYCHAIN_HINT : undefined}
        />
      );
    case 'plan':
      return (
        <MigrationPlanView
          plan={phase.plan}
          accountsOnly={accountsOnly}
          onChoose={(only) => {
            void choose(only);
          }}
        />
      );
    case 'done':
      return <MigrationDone plan={phase.plan} />;
    case 'undone':
      return <MigrationUndoneView result={phase.result} />;
    case 'failed':
      return <MigrationFailed message={phase.message} undoable={phase.undoable} />;
  }
}

export function MigrationDialog({ inert }: { inert: boolean }) {
  const close = useUi((state) => state.close);
  const phase = useMigration((state) => state.phase);
  return (
    <Dialog
      title="从 agy-bar 迁移"
      inert={inert}
      onClose={close}
      width={580}
      dismissible={phase.kind !== 'running'}
      footer={<Footer phase={phase} />}
    >
      <Body phase={phase} />
    </Dialog>
  );
}
