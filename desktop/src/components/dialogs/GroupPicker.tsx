/**
 * [INPUT]
 * - components/ui/Button::Button (POS: 按钮)
 * - components/ui/Icon::Icon (POS: 图标)
 * - domain/format::localPart (POS: 文案格式化)
 * - domain/rotation::GROUP_NAME_MAX (POS: 轮换分组)
 * - domain/types::Account (POS: 领域类型)
 * - state/accounts::useAccounts (POS: 账号状态)
 * [OUTPUT]
 * - GroupPicker: 轮换分组选择
 * [POS] 轮换分组选择。账号卡片里为账号选择轮换分组：不参与轮换、已有的某个分组，或新建一个分组；
 *       新建时输入分组名，回车确认、Esc 放弃。
 */

import { useEffect, useRef, useState } from 'react';
import { localPart } from '../../domain/format';
import { GROUP_NAME_MAX } from '../../domain/rotation';
import type { Account } from '../../domain/types';
import { useAccounts } from '../../state/accounts';
import { Button } from '../ui/Button';
import { Icon } from '../ui/Icon';

export function GroupPicker({ account, groups }: { account: Account; groups: readonly string[] }) {
  const setRotationGroup = useAccounts((state) => state.setRotationGroup);
  const [draft, setDraft] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const field = useRef<HTMLInputElement>(null);
  const name = localPart(account.email);
  const typing = draft !== null;

  useEffect(() => {
    if (typing) field.current?.focus();
  }, [typing]);

  const save = async (group: string): Promise<boolean> => {
    setSaving(true);
    const saved = await setRotationGroup(account.email, group);
    setSaving(false);
    return saved;
  };

  if (draft !== null) {
    return (
      <form
        className="group-picker"
        onSubmit={(event) => {
          event.preventDefault();
          if (saving || draft.trim() === '') return;
          void save(draft).then((saved) => {
            if (saved) setDraft(null);
          });
        }}
      >
        <input
          ref={field}
          className="input"
          aria-label={`${name} 的新分组名`}
          placeholder="新分组名，例如 Pro"
          maxLength={GROUP_NAME_MAX}
          value={draft}
          onChange={(event) => {
            setDraft(event.target.value);
          }}
          onKeyDown={(event) => {
            if (event.key !== 'Escape') return;
            event.stopPropagation();
            setDraft(null);
          }}
        />
        <Button small variant="primary" type="submit" busy={saving} disabled={draft.trim() === ''}>
          确定
        </Button>
        <Button
          small
          disabled={saving}
          onClick={() => {
            setDraft(null);
          }}
        >
          取消
        </Button>
      </form>
    );
  }

  return (
    <label className="group-picker">
      <span className="muted">轮换分组</span>
      <span className="select-wrap">
        <select
          className="select"
          aria-label={`${name} 的轮换分组`}
          disabled={saving}
          value={account.rotation_group ?? ''}
          onChange={(event) => {
            // By position: a group may be named anything printable, so no value can mean "new".
            const index = event.target.selectedIndex;
            if (index > groups.length) setDraft('');
            else void save(groups[index - 1] ?? '');
          }}
        >
          <option value="">不参与轮换</option>
          {groups.map((group) => (
            <option key={group} value={group}>
              {group}
            </option>
          ))}
          <option>新建分组…</option>
        </select>
        <span className="select-wrap__chevron" aria-hidden="true">
          <Icon name="chevron" size={14} />
        </span>
      </span>
    </label>
  );
}
