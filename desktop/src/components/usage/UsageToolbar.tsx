/**
 * [INPUT]
 * - components/ui/Button::Button (POS: 按钮)
 * - components/ui/Icon::Icon (POS: 图标)
 * - domain/usage::PERIOD_TAB, USAGE_PERIODS, UsagePeriod (POS: 用量报告的数据)
 * - domain/usageFormat::clock (POS: 用量数字的写法)
 * [OUTPUT]
 * - UsageToolbar: 时间范围切换与更新状态
 * [POS] 用量面板的工具栏。一个全局的时间范围切换（←→ 键切换，滑块跟随），右侧说明数字是几点读的、
 *       正在更新，或这次没能更新（数字仍是上次的）；刷新按钮在读取中不可用。
 */

import { useRef } from 'react';
import type { CSSProperties, KeyboardEvent } from 'react';
import { PERIOD_TAB, USAGE_PERIODS } from '../../domain/usage';
import type { UsagePeriod } from '../../domain/usage';
import { clock } from '../../domain/usageFormat';
import { Button } from '../ui/Button';
import { Icon } from '../ui/Icon';

interface UsageToolbarProps {
  period: UsagePeriod;
  onPeriod: (period: UsagePeriod) => void;
  /** When the numbers shown were read, in milliseconds. */
  readAt: number;
  loading: boolean;
  /** Why the last reading failed; empty when it did not. */
  failure: string;
  onRefresh: () => void;
}

/** The tab a key moves to from tab `current`, or null for a key that moves nowhere. */
function tabAfter(key: string, current: number, count: number): number | null {
  switch (key) {
    case 'ArrowRight':
      return (current + 1) % count;
    case 'ArrowLeft':
      return (current + count - 1) % count;
    case 'Home':
      return 0;
    case 'End':
      return count - 1;
    default:
      return null;
  }
}

function statusOf(loading: boolean, failure: string, readAt: number): string {
  if (loading) return '正在更新…';
  return failure === '' ? `已更新 ${clock(readAt)}` : `没能更新：${failure}（显示的是上次的数字）`;
}

export function UsageToolbar({
  period,
  onPeriod,
  readAt,
  loading,
  failure,
  onRefresh,
}: UsageToolbarProps) {
  const tabs = useRef<(HTMLButtonElement | null)[]>([]);
  const index = USAGE_PERIODS.indexOf(period);

  function onKeyDown(event: KeyboardEvent<HTMLDivElement>): void {
    const target = tabAfter(event.key, index, USAGE_PERIODS.length);
    const next = target === null ? undefined : USAGE_PERIODS[target];
    if (target === null || next === undefined) return;
    event.preventDefault();
    onPeriod(next);
    tabs.current[target]?.focus();
  }

  const failed = !loading && failure !== '';
  return (
    <div className="usage-toolbar">
      <div
        className="usage-tabs"
        role="tablist"
        aria-label="时间范围"
        style={{ '--index': index } as CSSProperties}
        onKeyDown={onKeyDown}
      >
        <span className="usage-tabs__thumb" aria-hidden="true" />
        {USAGE_PERIODS.map((value, position) => (
          <button
            key={value}
            ref={(element) => {
              tabs.current[position] = element;
            }}
            type="button"
            role="tab"
            className="usage-tabs__item"
            aria-selected={value === period}
            tabIndex={value === period ? 0 : -1}
            data-autofocus={value === period ? '' : undefined}
            onClick={() => {
              onPeriod(value);
            }}
          >
            {PERIOD_TAB[value]}
          </button>
        ))}
      </div>
      <div className="usage-status">
        <span
          className={failed ? 'usage-status__text is-failed' : 'usage-status__text'}
          title={failed ? failure : undefined}
          aria-live="polite"
        >
          {statusOf(loading, failure, readAt)}
        </span>
        <Button
          variant="ghost"
          small
          busy={loading}
          icon={<Icon name="refresh" />}
          aria-label="刷新用量"
          title="重新读取用量"
          onClick={onRefresh}
        />
      </div>
    </div>
  );
}
