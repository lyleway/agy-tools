/**
 * [INPUT]
 * - components/ui/Pill::Pill, PillTone (POS: 状态标签)
 * - domain/migration::accountDetails, nothingToDo, removalLines, settingsLines, takeoverLines,
 *   AccountAction, MigrationAccount, MigrationPlan (POS: 从 agy-bar 迁移)
 * [OUTPUT]
 * - MigrationPlanView: 迁移计划预览
 * - Lines: 一组要点
 * [POS] 迁移计划预览。迁移之前把话说清楚：哪些账号会带过来、一并沿用哪些设置、agy管家 接手什么、
 *       拿掉 agy-bar 的什么、哪些要留意；可以选只带账号、让 agy-bar 保持原样。
 */

import type { ReactNode } from 'react';
import { accountDetails, nothingToDo, removalLines, settingsLines, takeoverLines } from '../../domain/migration';
import type { AccountAction, MigrationAccount, MigrationPlan } from '../../domain/migration';
import { Pill } from '../ui/Pill';
import type { PillTone } from '../ui/Pill';

const TAGS: Record<AccountAction, { label: string; tone: PillTone }> = {
  add: { label: '导入', tone: 'good' },
  pending: { label: '导入', tone: 'good' },
  exists: { label: '已有', tone: 'muted' },
  skip: { label: '跳过', tone: 'warn' },
};

const CUSTOM_AGY_HOW = '想让你自己的 agy 命令也经过 agy管家：把那条命令里的 agy 换成 agy-auto';

export function Lines({ lines }: { lines: string[] }) {
  return (
    <ul className="migrate-list">
      {lines.map((line) => (
        <li key={line}>{line}</li>
      ))}
    </ul>
  );
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="migrate-section">
      <h3 className="migrate-section__title">{title}</h3>
      {children}
    </section>
  );
}

function AccountList({ accounts }: { accounts: MigrationAccount[] }) {
  return (
    <ul className="migrate-accounts">
      {accounts.map((item, index) => {
        const tag = TAGS[item.action];
        const details = accountDetails(item);
        return (
          <li key={`${String(index)}-${item.name}`} className="migrate-account">
            <span className="migrate-account__name">{item.name}</span>
            <Pill tone={tag.tone}>{tag.label}</Pill>
            {details !== '' && <span className="migrate-account__meta">{details}</span>}
            {item.note !== '' && <span className="migrate-account__meta">{item.note}</span>}
          </li>
        );
      })}
    </ul>
  );
}

interface MigrationPlanViewProps {
  plan: MigrationPlan;
  accountsOnly: boolean;
  onChoose: (accountsOnly: boolean) => void;
}

export function MigrationPlanView({ plan, accountsOnly, onChoose }: MigrationPlanViewProps) {
  if (!plan.found) {
    return <p className="setting__text">没有找到 agy-bar 留下的账号或设置，不需要迁移。</p>;
  }
  const settings = settingsLines(plan);
  const takeover = takeoverLines(plan);
  const removal = removalLines(plan);
  const notes = plan.custom_agy ? [...plan.notes, CUSTOM_AGY_HOW] : plan.notes;
  return (
    <>
      <p className="setting__text">
        {nothingToDo(plan)
          ? 'agy-bar 的账号都已经在 agy管家 里了，没有需要迁移的内容。'
          : accountsOnly
            ? '只把账号和设置带到 agy管家，agy-bar 保持原样，继续使用。'
            : '把 agy-bar 的账号和设置带到 agy管家，由 agy管家 接手，之后只用它就够了。'}
      </p>
      {plan.blocked !== '' && (
        <div className="notice" role="alert">
          <p>{plan.blocked}</p>
        </div>
      )}
      {plan.accounts.length > 0 && (
        <Section title={`账号（${String(plan.accounts.length)} 个）`}>
          <AccountList accounts={plan.accounts} />
        </Section>
      )}
      {settings.length > 0 && (
        <Section title="一并沿用的设置">
          <Lines lines={settings} />
        </Section>
      )}
      {(plan.switch_over || accountsOnly) && (
        <label className="toggle-row migrate-mode">
          <input
            type="checkbox"
            checked={accountsOnly}
            onChange={(event) => {
              onChoose(event.target.checked);
            }}
          />
          <span className="toggle-row__text">
            <span className="toggle-row__title">只带走账号，让 agy-bar 保持原样</span>
            <span className="field__hint">
              两个工具会同时留在 agy 里，两边都有的 /swap 等命令会重复，建议迁移后只保留一个。
            </span>
          </span>
        </label>
      )}
      {takeover.length > 0 && (
        <Section title="agy管家 接手">
          <Lines lines={takeover} />
        </Section>
      )}
      {removal.length > 0 && (
        <Section title="拿掉 agy-bar 的接入">
          <Lines lines={removal} />
        </Section>
      )}
      {notes.length > 0 && (
        <Section title="请注意">
          <Lines lines={notes} />
        </Section>
      )}
    </>
  );
}
