/**
 * [INPUT]
 * - domain/usage::UsageReport (POS: 用量报告的数据)
 * - domain/usageChart::BarUnit, chartOf (POS: 用量图表的数据)
 * - domain/usageFormat::tokens (POS: 用量数字的写法)
 * [OUTPUT]
 * - UsageChart: 每日（或每周）用量柱状图
 * [POS] 用量图表。柱高对着整齐的网格线，悬停或键盘聚焦某一柱时标题栏读出那一天的数字，否则读出最高的一天；
 *       柱子可以 Tab 进入，用 ←/→/Home/End 逐柱移动，位置与焦点同步；整段时间都没有用量时只画空的时间窗并说明，
 *       卡片的位置与大小不变。柱子只用 CSS 升起，没有任何计时器。
 */

import { useMemo, useRef, useState } from 'react';
import type { CSSProperties, FocusEvent, KeyboardEvent } from 'react';
import type { UsageReport } from '../../domain/usage';
import { chartOf } from '../../domain/usageChart';
import type { BarUnit } from '../../domain/usageChart';
import { tokens } from '../../domain/usageFormat';

function headingOf(report: UsageReport, unit: BarUnit): string {
  // Today alone is drawn against the week it belongs to, and the heading says so.
  const scope = report.period === 'today' ? '近 7 天' : '';
  return `${scope}${unit === 'day' ? '每日' : '每周'}用量`;
}

function barAfter(key: string, current: number, count: number): number | null {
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

export function UsageChart({ report }: { report: UsageReport }) {
  const chart = useMemo(() => chartOf(report), [report]);
  const [hovered, setHovered] = useState<number | null>(null);
  const [focused, setFocused] = useState<number | null>(null);
  const bars = useRef<(HTMLButtonElement | null)[]>([]);
  // With nothing used the window is still drawn, bare, so the card keeps its place and size.
  const busiest = chart.bars[chart.peak];
  const heading = headingOf(report, chart.unit);
  const active = hovered ?? focused;
  const shown = active === null ? undefined : chart.bars[active];
  const verdict = busiest === undefined ? '这段时间没有用量' : `最高 ${busiest.title}`;
  const readout = shown === undefined ? verdict : shown.title;
  const stop = chart.peak >= 0 ? chart.peak : Math.max(chart.bars.length - 1, 0);
  const tabStop = focused ?? stop;

  function moveTo(event: KeyboardEvent<HTMLButtonElement>, index: number): void {
    const target = barAfter(event.key, index, chart.bars.length);
    if (target === null) return;
    event.preventDefault();
    setFocused(target);
    bars.current[target]?.focus();
  }

  return (
    <section className="usage-card usage-chart" aria-label={heading}>
      <header className="usage-card__head">
        <h3 className="usage-card__title">{heading}</h3>
        <p className="usage-chart__readout">{readout}</p>
      </header>
      <div className="usage-chart__plot">
        <div className="usage-chart__grid" aria-hidden="true">
          {chart.ticks.map((tick) => (
            <div
              key={tick}
              className="usage-chart__line"
              style={{ bottom: `${String((tick / chart.top) * 100)}%` }}
            >
              <span>{tokens(tick)}</span>
            </div>
          ))}
        </div>
        <ol
          className="usage-chart__bars"
          aria-label={heading}
          onMouseLeave={() => {
            setHovered(null);
          }}
          onBlur={(event: FocusEvent<HTMLOListElement>) => {
            const next = event.relatedTarget;
            if (!(next instanceof Node) || !event.currentTarget.contains(next)) {
              setFocused(null);
            }
          }}
        >
          {chart.bars.map((bar, index) => (
            <li
              key={bar.start}
              className={bar.tokens === 0 ? 'is-empty' : undefined}
              style={{ '--i': index, '--h': chart.top === 0 ? 0 : bar.tokens / chart.top } as CSSProperties}
              onMouseEnter={() => {
                setHovered(index);
              }}
            >
              <button
                ref={(element) => {
                  bars.current[index] = element;
                }}
                type="button"
                className="usage-chart__bar"
                tabIndex={index === tabStop ? 0 : -1}
                aria-label={bar.title}
                onFocus={() => {
                  setFocused(index);
                }}
                onKeyDown={(event) => {
                  moveTo(event, index);
                }}
              />
            </li>
          ))}
        </ol>
      </div>
      <ol className="usage-chart__axis" aria-hidden="true">
        {chart.bars.map((bar) => (
          <li key={bar.start}>
            <span>{bar.label}</span>
          </li>
        ))}
      </ol>
    </section>
  );
}
