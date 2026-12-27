/**
 * [INPUT]
 * - domain/accountTraits::ALIAS_MAX, parseWeight, WEIGHT_MAX, WEIGHT_MIN (POS: 账号的权重与别名)
 * - domain/format::localPart (POS: 文案格式化)
 * - domain/types::Account (POS: 领域类型)
 * - state/accounts::useAccounts (POS: 账号状态)
 * - state/ui::useUi (POS: 界面状态)
 * [OUTPUT]
 * - AccountTraits: 账号的别名与权重
 * [POS] 账号卡片里的别名与权重。别名是代替邮箱输入的短名字；权重决定自动换号时先选谁，只对在轮换分组里
 *       的账号有意义，所以其余账号只显示别名。回车或离开输入框时保存，Esc 放弃；核心不接受时说明原因，
 *       并把输入框还原成它实际保存的值。
 */

import { useRef, useState } from 'react';
import type { InputHTMLAttributes } from 'react';
import { ALIAS_MAX, WEIGHT_MAX, WEIGHT_MIN, parseWeight } from '../../domain/accountTraits';
import { localPart } from '../../domain/format';
import type { Account } from '../../domain/types';
import { useAccounts } from '../../state/accounts';
import { useUi } from '../../state/ui';

interface TraitFieldProps {
  label: string;
  /** Said by the field to screen readers, with the account it is for. */
  name: string;
  hint: string;
  /** What the core keeps, as text. */
  value: string;
  /** Keeps what was typed; resolves with whether it was kept. */
  save: (typed: string) => Promise<boolean>;
  input: InputHTMLAttributes<HTMLInputElement>;
}

function TraitField({ label, name, hint, value, save, input }: TraitFieldProps) {
  const [draft, setDraft] = useState(value);
  const [shown, setShown] = useState(value);
  const saving = useRef(false);

  // What the core keeps is what shows, also after the accounts were read again; done while
  // rendering so the field keeps its focus.
  if (shown !== value) {
    setShown(value);
    setDraft(value);
  }

  const commit = async () => {
    const typed = draft.trim();
    if (saving.current) return;
    if (typed === value) {
      setDraft(value);
      return;
    }
    saving.current = true;
    const kept = await save(typed).finally(() => {
      saving.current = false;
    });
    if (!kept) setDraft(value);
  };

  // A form, so that Enter is the browser's own "done": it leaves alone the Enter that only confirms
  // what an input method is composing.
  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        void commit();
      }}
    >
      <label className="trait" title={hint}>
        <span className="muted">{label}</span>
        <input
          {...input}
          className={`input trait__input${input.className ? ` ${input.className}` : ''}`}
          aria-label={name}
          value={draft}
          spellCheck={false}
          autoComplete="off"
          onChange={(event) => {
            setDraft(event.target.value);
          }}
          onBlur={() => {
            void commit();
          }}
          onKeyDown={(event) => {
            if (event.key !== 'Escape') return;
            // The dialog closes on Esc; here it only gives up the edit.
            event.stopPropagation();
            setDraft(value);
          }}
        />
      </label>
    </form>
  );
}

export function AccountTraits({ account }: { account: Account }) {
  const setAlias = useAccounts((state) => state.setAlias);
  const setWeight = useAccounts((state) => state.setWeight);
  const notify = useUi((state) => state.notify);
  const name = localPart(account.email);

  const saveWeight = async (typed: string): Promise<boolean> => {
    const weight = parseWeight(typed);
    if (weight === null) {
      notify(`权重要是 ${String(WEIGHT_MIN)} 到 ${String(WEIGHT_MAX)} 之间的整数`, 'error');
      return false;
    }
    return setWeight(account.email, weight);
  };

  return (
    <div className="account-traits">
      <TraitField
        label="别名"
        name={`${name} 的别名`}
        hint="给账号起个短名字，可以代替邮箱来输入，例如 /swap work"
        value={account.alias}
        save={(typed) => setAlias(account.email, typed)}
        input={{ maxLength: ALIAS_MAX, placeholder: '没有别名' }}
      />
      {account.rotation_group !== null && (
        <TraitField
          label="权重"
          name={`${name} 的权重`}
          hint={`自动换号时，权重高的账号先被选中；权重相同时，优先用快重置且额度够的账号，其次额度多的（${String(WEIGHT_MIN)} 到 ${String(WEIGHT_MAX)}，默认 50）`}
          value={String(account.weight)}
          save={saveWeight}
          input={{ maxLength: 3, inputMode: 'numeric', className: 'trait__input--number' }}
        />
      )}
    </div>
  );
}
