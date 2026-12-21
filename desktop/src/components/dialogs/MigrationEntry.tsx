/**
 * [INPUT]
 * - components/ui/Button::Button (POS: 按钮)
 * - components/ui/Icon::Icon (POS: 图标)
 * - domain/migration::tally, worthOffering (POS: 从 agy-bar 迁移)
 * - state/commands::openMigration (POS: 用户命令)
 * - state/migration::useMigration (POS: 从 agy-bar 迁移)
 * [OUTPUT]
 * - MigrationEntry: 终端设置里的迁移入口
 * [POS] 迁移入口。终端设置里的一行：agy-bar 还有内容没迁移，或者已经迁移过、还能撤销时出现，
 *       点开迁移向导；这台电脑上没有 agy-bar 的痕迹时不出现。
 */

import { tally, worthOffering } from '../../domain/migration';
import { openMigration } from '../../state/commands';
import { useMigration } from '../../state/migration';
import { Button } from '../ui/Button';
import { Icon } from '../ui/Icon';

export function MigrationEntry() {
  const seen = useMigration((state) => state.seen);
  if (seen === null) return null;
  const pending = worthOffering(seen);
  if (!pending && seen.undoable === '') return null;

  const { incoming } = tally(seen);
  const text = pending
    ? `发现 agy-bar 留下的内容${incoming > 0 ? `，有 ${String(incoming)} 个账号可以带过来` : ''}。迁移后只用 agy管家 就够了。`
    : '已经从 agy-bar 迁移过来。要回到迁移之前，可以在这里撤销。';
  return (
    <section className="setting">
      <div className="setting__head">
        <Icon name="rotate" size={15} />
        <h3 className="setting__title">从 agy-bar 迁移</h3>
      </div>
      <p className="setting__text">{text}</p>
      <div className="setting__actions">
        <Button small variant={pending ? 'primary' : 'secondary'} onClick={openMigration}>
          {pending ? '查看并迁移' : '查看或撤销'}
        </Button>
      </div>
    </section>
  );
}
