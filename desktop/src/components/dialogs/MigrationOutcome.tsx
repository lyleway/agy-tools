/**
 * [INPUT]
 * - components/dialogs/MigrationPlanView::Lines (POS: 迁移计划预览)
 * - components/ui/FlowState::FlowOutcome (POS: 流程状态)
 * - domain/migration::tally, MigrationPlan, MigrationUndone (POS: 从 agy-bar 迁移)
 * [OUTPUT]
 * - MigrationDone / MigrationUndoneView / MigrationFailed: 迁移完成、撤销完成与没有成功的结局页
 * [POS] 迁移结局页。迁移做完、撤销做完、或没有做成之后，如实说明发生了什么、还有什么要留意。
 */

import { tally } from '../../domain/migration';
import type { MigrationPlan, MigrationUndone } from '../../domain/migration';
import { FlowOutcome } from '../ui/FlowState';
import { Lines } from './MigrationPlanView';

function summary(plan: MigrationPlan): string[] {
  const { incoming, present, skipped } = tally(plan);
  const lines: string[] = [];
  if (incoming > 0) lines.push(`已导入 ${String(incoming)} 个账号`);
  if (present > 0) lines.push(`${String(present)} 个账号原本就在 agy管家 里，没有重复导入`);
  if (skipped > 0) lines.push(`${String(skipped)} 个账号没有导入，原因见下面`);
  if (plan.switch_over) {
    lines.push('agy-bar 接入 agy 的部分已经拿掉，由 agy管家 接手；新打开的终端里输入 agy 即可');
  }
  return lines;
}

export function MigrationDone({ plan }: { plan: MigrationPlan }) {
  const problems = plan.accounts
    .filter((item) => item.action === 'skip')
    .map((item) => `${item.name}：${item.note}`);
  return (
    <>
      <FlowOutcome tone="good" title="迁移完成" />
      <Lines lines={summary(plan)} />
      {(problems.length > 0 || plan.notes.length > 0) && (
        <>
          <h3 className="migrate-section__title">请注意</h3>
          <Lines lines={[...problems, ...plan.notes]} />
        </>
      )}
      <p className="field__hint">
        想回到迁移之前，可以撤销：被改动的文件会还原，刚导入的账号会移除；迁移之后你又改过的文件不会动。
      </p>
    </>
  );
}

export function MigrationUndoneView({ result }: { result: MigrationUndone }) {
  return (
    <>
      <FlowOutcome
        tone="good"
        title="已撤销"
        detail={`还原了 ${String(result.restored)} 个文件，移除了 ${String(result.logins_removed)} 个导入的账号。`}
      />
      {result.logins_kept > 0 && (
        <p className="field__hint">
          有 {String(result.logins_kept)} 个账号的登录在迁移之后更新过，仍保留在 agy管家 里。
        </p>
      )}
      {result.kept.length > 0 && (
        <>
          <h3 className="migrate-section__title">这些文件在迁移之后被改过，没有动它们</h3>
          <Lines lines={result.kept} />
        </>
      )}
    </>
  );
}

export function MigrationFailed({ message, undoable }: { message: string; undoable: boolean }) {
  return (
    <FlowOutcome tone="low" title="没有完成" detail={message}>
      {undoable && <p className="muted">已经做的改动可以撤销。</p>}
    </FlowOutcome>
  );
}
