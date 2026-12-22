/**
 * [INPUT]
 * - domain/usage::UsageReport (POS: 用量报告的数据)
 * - domain/usageChart::BarUnit, chartOf (POS: 用量图表的数据)
 * - domain/usageFormat::tokens (POS: 用量数字的写法)
 * [OUTPUT]
 * - UsageChart: 每日（或每周）用量柱状图
 * [POS] 用量图表。柱高对着整齐的网格线，悬停某一柱时标题栏读出那一天的数字，不悬停时读出最高的一天；
 *       整段时间都没有用量时只画空的时间窗并说明，卡片的位置与大小不变。柱子只用 CSS 升起，没有任何计时器。
 */

import { useMemo, useState } from 'react';
import type { CSSProperties } from 'react';
import type { UsageReport } from '../../domain/usage';
import { chartOf } from '../../domain/usageChart';
import type { BarUnit } from '../../domain/usageChart';
import { tokens } from '../../domain/usageFormat';

function headingOf(report: UsageReport, unit: BarUnit): string {
  // Today alone is drawn against the week it belongs to, and the heading says so.
  const scope = report.period === 'today' ? '近 7 天' : '';
  return `${scope}${unit === 'day' ? '每日' : '每周'}用量`;
}

export function UsageChart({ report }: { report: UsageReport }) {
  const chart = useMemo(() => chartOf(report), [report]);
  const [active, setActive] = useState<number | null>(null);
  // With nothing used the window is still drawn, bare, so the card keeps its place and size.
  const busiest = chart.bars[chart.peak];
  const heading = headingOf(report, chart.unit);
  const hovered = active === null ? undefined : chart.bars[active];
  const verdict = busiest === undefined ? '这段时间没有用量' : `最高 ${busiest.title}`;
  const readout = hovered === undefined ? verdict : hovered.title;
  return (
    <section className="usage-card usage-chart" aria-label={heading}>
      <header className="usage-card__head">
        <h3 className="usage-card__title">{heading}</h3>
        <p className="usage-chart__readout">{readout}</p>
      </header>
      <div className="usage-chart__plot" role="img" aria-label={`${heading}，${verdict}`}>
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
          onMouseLeave={() => {
            setActive(null);
          }}
        >
          {chart.bars.map((bar, index) => (
            <li
              key={bar.start}
              className={bar.tokens === 0 ? 'is-empty' : undefined}
              style={{ '--i': index, '--h': chart.top === 0 ? 0 : bar.tokens / chart.top } as CSSProperties}
              onMouseEnter={() => {
                setActive(index);
              }}
            >
              <span className="usage-chart__bar" />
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
