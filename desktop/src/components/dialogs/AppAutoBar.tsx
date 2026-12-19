/**
 * [INPUT]
 * - components/ui/Icon::Icon (POS: 图标)
 * - domain/rotation::switchableGroups (POS: 轮换分组)
 * - state/accounts::useAccounts (POS: 账号状态)
 * - state/appAuto::useAppAuto (POS: 桌面应用自动换号)
 * [OUTPUT]
 * - AppAutoBar: Antigravity 桌面应用自动换号设置条
 * [POS] 桌面应用自动换号设置条。账号管理里为 Antigravity 桌面应用选一个轮换分组：额度快用完时它会自动
 *       换到该分组里额度充足的账号；不选就不自动换。只在这个应用能在这里切换（或已选过分组）时出现。
 */

import { switchableGroups } from '../../domain/rotation';
import { useAccounts } from '../../state/accounts';
import { useAppAuto } from '../../state/appAuto';
import { Icon } from '../ui/Icon';

const WHAT_HAPPENS =
  'Antigravity 的额度快用完时，自动换到该分组里额度充足的账号，无需重启；需要 Agy 管家保持运行，换号后它可能会请你确认一次使用条款。';

export function AppAutoBar() {
  const snapshot = useAccounts((state) => state.snapshot);
  const saving = useAppAuto((state) => state.saving);
  const setGroup = useAppAuto((state) => state.setGroup);
  const chosen = snapshot?.app_auto_group ?? '';
  if (!snapshot || (snapshot.app_email === undefined && chosen === '')) return null;

  const groups = switchableGroups(snapshot.accounts);
  const tooSmall = chosen !== '' && !groups.includes(chosen);
  const choices = tooSmall ? [...groups, chosen] : groups;
  let hint = WHAT_HAPPENS;
  if (choices.length === 0) hint = '先把至少 2 个账号设到同一个轮换分组，才能开启自动换号。';
  else if (tooSmall) hint = `「${chosen}」里的账号不足 2 个，暂时换不了；再给它加一个账号即可。`;

  return (
    <div className="setting-bar app-auto-bar">
      <div className="setting-bar__summary">
        <Icon name="rotate" size={14} />
        <span className="setting-bar__label">Antigravity 自动换号</span>
      </div>
      <label className="group-picker">
        <span className="select-wrap">
          <select
            className="select"
            aria-label="Antigravity 自动换号的分组"
            disabled={saving || choices.length === 0}
            value={chosen}
            onChange={(event) => {
              void setGroup(event.target.value);
            }}
          >
            <option value="">不自动换号</option>
            {choices.map((group) => (
              <option key={group} value={group}>
                {group}
              </option>
            ))}
          </select>
          <span className="select-wrap__chevron" aria-hidden="true">
            <Icon name="chevron" size={14} />
          </span>
        </span>
      </label>
      <p className="field__hint app-auto-bar__hint">{hint}</p>
    </div>
  );
}
