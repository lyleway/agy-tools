/**
 * [INPUT]
 * - components/ui/Button::Button (POS: 按钮)
 * - components/ui/Icon::Icon (POS: 图标)
 * - domain/migration::tally, worthOffering (POS: 从 agy-bar 迁移)
 * - state/commands::openMigration (POS: 用户命令)
 * - state/migration::useMigration (POS: 从 agy-bar 迁移)
 * [OUTPUT]
 * - MigrationBanner: 迁移提示横幅
 * [POS] 迁移提示横幅。这台电脑上的 agy-bar 还有内容没迁移时提示一次，可以直接去看迁移计划，或选择
 *       不再提示（之后仍可以在终端设置里迁移）。
 */

import { tally, worthOffering } from '../domain/migration';
import { openMigration } from '../state/commands';
import { useMigration } from '../state/migration';
import { Button } from './ui/Button';
import { Icon } from './ui/Icon';

export function MigrationBanner() {
  const seen = useMigration((state) => state.seen);
  const declined = useMigration((state) => state.declined);
  const decline = useMigration((state) => state.decline);
  if (declined || seen === null || !worthOffering(seen)) return null;

  const { incoming } = tally(seen);
  return (
    <div className="session-banner" role="status">
      <Icon name="rotate" size={15} />
      <span className="session-banner__text">
        发现 agy-bar{incoming > 0 ? `，有 ${String(incoming)} 个账号可以带过来` : ''}。迁移到 agy管家 之后，只用它就够了。
      </span>
      <Button variant="primary" small onClick={openMigration}>
        查看并迁移
      </Button>
      <Button variant="ghost" small onClick={decline}>
        不再提示
      </Button>
    </div>
  );
}
