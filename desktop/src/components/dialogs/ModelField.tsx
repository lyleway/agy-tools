/**
 * [INPUT]
 * - components/ui/Icon::Icon (POS: 图标)
 * - domain/format::localPart (POS: 文案格式化)
 * - domain/gemini4::modelsOf (POS: Gemini 4 Neon, Gemini 4 Carbon 支持判定)
 * - domain/modelChoices::baseModelGroups, BaseModelOption, ModelChoices, ModelVariant, pickVariant
 *   (POS: 新会话候选与模型选项)
 * - domain/quota::autoPick (POS: 额度读取与自动选号)
 * - domain/rotation::autoGroup (POS: 轮换分组)
 * - domain/types::Account, Family (POS: 领域类型)
 * [OUTPUT]
 * - ModelField: 模型选择
 * [POS] 模型选择。新会话的模型下拉：按家族分组，标注有几个账号提供，并说明所选账号与额度的影响；
 *       模型固定时只显示它的名字。
 */

import { modelsOf } from '../../domain/gemini4';
import { localPart } from '../../domain/format';
import { baseModelGroups, pickVariant } from '../../domain/modelChoices';
import type { BaseModelOption, ModelChoices, ModelVariant } from '../../domain/modelChoices';
import { autoPick } from '../../domain/quota';
import { autoGroup } from '../../domain/rotation';
import type { Account, Family } from '../../domain/types';
import { Icon } from '../ui/Icon';

interface ModelFieldProps {
  accounts: Account[];
  /** `auto:<group>` or the e-mail of the account the session is pinned to. */
  account: string;
  choices: ModelChoices;
  /** The model id chosen; empty for agy's default. */
  value: string;
  family: Family | null;
  /** Said under the field right after the choice was changed for the user. */
  note: string;
  /** The model is fixed (a conversation being continued): it is shown but not offered for change. */
  lockedName?: string;
  now: number;
  onChange: (modelId: string) => void;
}

/** What is worth knowing about the choice; the rest of it is in the field itself. */
function hintsFor({ accounts, account, choices, value, family, note, lockedName, now }: ModelFieldProps): string[] {
  if (note !== '') return [note];
  const group = autoGroup(account);
  const hints: string[] = [];
  if (lockedName === undefined) {
    if (choices.known === 0) {
      return [
        group !== null
          ? '暂时读取不到可选的模型，先使用默认模型。'
          : `暂时读取不到 ${localPart(account)} 能用的模型，先使用默认模型。`,
      ];
    }
    const count = choices.groups.flatMap((group) => group.options).find((option) => option.id === value)?.count;
    if (group !== null && choices.known > 1 && count === 1) {
      hints.push('分组里只有 1 个账号支持这个模型，它的额度用完时无法自动换号。');
    }
  }
  if (family !== null) {
    // What the session would use: the chosen account, or the one its group starts on.
    const used =
      group !== null
        ? autoPick(accounts, group, family, now, value)
        : accounts.find((item) => item.email === account);
    const shared = used ? modelsOf(used, family) : [];
    if (shared.length > 0) hints.push(`共用额度的模型：${shared.join('、')}`);
  }
  return hints;
}

/** A model offered by only some of the accounts a group rotates between says so. */
function labelOf(option: BaseModelOption, known: number): string {
  if (known > 1 && option.count < known) return `${option.name} · 仅 ${String(option.count)} 个账号`;
  return option.name;
}

function depthLabel(variant: ModelVariant, baseCount: number, known: number): string {
  const label = variant.depth ?? variant.id;
  if (known > 1 && variant.count < baseCount) {
    return `${label} · 仅 ${String(variant.count)} 个账号`;
  }
  return label;
}

export function ModelField(props: ModelFieldProps) {
  const { choices, value, lockedName, onChange } = props;
  const baseGroups = baseModelGroups(choices);
  const allBases = baseGroups.flatMap((group) => group.options);
  const activeBase = value === '' ? undefined : allBases.find((base) => base.variants.some((v) => v.id === value));
  const activeDepth = activeBase?.variants.find((v) => v.id === value)?.depth ?? null;
  const showDepth = lockedName === undefined && activeBase !== undefined && activeBase.variants.length > 1;

  return (
    <div className="field">
      <label className="field__label" htmlFor="session-model">
        模型
      </label>
      <div className="model-selects">
        <div className="select-wrap model-selects__model">
          <select
            id="session-model"
            className="select"
            value={lockedName !== undefined ? value : (activeBase?.key ?? '')}
            disabled={lockedName !== undefined}
            onChange={(event) => {
              const key = event.target.value;
              if (key === '') {
                onChange('');
                return;
              }
              const nextBase = allBases.find((base) => base.key === key);
              const nextVariant = nextBase ? pickVariant(nextBase.variants, activeDepth) : undefined;
              if (nextVariant) onChange(nextVariant.id);
            }}
          >
            {lockedName === undefined ? (
              <>
                <option value="">默认模型</option>
                {baseGroups.map((group) => {
                  const options = group.options.map((option) => (
                    <option key={option.key} value={option.key}>
                      {labelOf(option, choices.known)}
                    </option>
                  ));
                  return group.label === null ? (
                    options
                  ) : (
                    <optgroup key={group.label} label={group.label}>
                      {options}
                    </optgroup>
                  );
                })}
              </>
            ) : (
              <option value={value}>{lockedName}</option>
            )}
          </select>
          <span className="select-wrap__chevron" aria-hidden="true">
            <Icon name="chevron" size={14} />
          </span>
        </div>
        {showDepth && (
          <div className="select-wrap model-selects__depth">
            <select
              id="session-model-depth"
              aria-label="思考深度"
              className="select"
              value={value}
              onChange={(event) => {
                onChange(event.target.value);
              }}
            >
              {activeBase.variants.map((variant) => (
                <option key={variant.id} value={variant.id}>
                  {depthLabel(variant, activeBase.count, choices.known)}
                </option>
              ))}
            </select>
            <span className="select-wrap__chevron" aria-hidden="true">
              <Icon name="chevron" size={14} />
            </span>
          </div>
        )}
      </div>
      {hintsFor(props).map((hint) => (
        <span key={hint} className="field__hint">
          {hint}
        </span>
      ))}
    </div>
  );
}
