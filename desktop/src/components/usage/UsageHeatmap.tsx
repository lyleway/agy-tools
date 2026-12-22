/**
 * [INPUT]
 * - domain/usage::UsageReport (POS: 用量报告的数据)
 * - domain/usageFormat::count, shortDate, tokens (POS: 用量数字的写法)
 * - domain/usageHeatmap::HeatLevel, heatmapOf (POS: 活跃度热力图的数据)
 * [OUTPUT]
 * - UsageHeatmap: 近几周活跃度热力图与整段历史的几个事实
 * [POS] 活跃度热力图。每格一天、每列一周，越忙越亮，悬停读出那一天；下面几条事实说的是整段历史，
 *       不随时间范围的选择而变，所以标题写明「近 N 周」。
 */

import { useMemo } from 'react';
import type { CSSProperties } from 'react';
import type { UsageReport } from '../../domain/usage';
import { count, shortDate, tokens } from '../../domain/usageFormat';
import { heatmapOf } from '../../domain/usageHeatmap';
import type { HeatLevel } from '../../domain/usageHeatmap';

/** Only some weekdays are named, as in the text report; the rows between are left blank. */
const WEEKDAY_NAMES = ['一', '', '三', '', '五', '', '日'];
const LEGEND_LEVELS: readonly HeatLevel[] = [0, 1, 2, 3, 4];

interface Fact {
  label: string;
  value: string;
}

function factsOf(report: UsageReport): Fact[] {
  const { overview } = report;
  const facts: Fact[] = [
    { label: '累计活跃', value: `${count(overview.active_days)} 天` },
    { label: '连续使用', value: `${count(overview.current_streak)} 天` },
    { label: '最长连续', value: `${count(overview.longest_streak)} 天` },
  ];
  if (overview.peak !== null) {
    facts.push({
      label: '最忙一天',
      value: `${shortDate(overview.peak.date)} · ${tokens(overview.peak.tokens)}`,
    });
  }
  return facts;
}

export function UsageHeatmap({ report }: { report: UsageReport }) {
  const map = useMemo(() => heatmapOf(report), [report]);
  const weeks = map.weeks.length;
  const heading = `近 ${String(weeks)} 周活跃度`;
  return (
    <section
      className="usage-card usage-heat"
      aria-label={heading}
      style={{ '--weeks': weeks } as CSSProperties}
    >
      <header className="usage-card__head">
        <h3 className="usage-card__title">{heading}</h3>
        <p className="usage-heat__legend" aria-hidden="true">
          <span>少</span>
          {LEGEND_LEVELS.map((level) => (
            <i key={level} className={`usage-heat__cell level-${String(level)}`} />
          ))}
          <span>多</span>
        </p>
      </header>
      <div className="usage-heat__months" aria-hidden="true">
        {map.months.map((month) => (
          <span key={month.column} style={{ gridColumn: month.column + 1 }}>
            {month.label}
          </span>
        ))}
      </div>
      <div className="usage-heat__body">
        <ol className="usage-heat__days" aria-hidden="true">
          {WEEKDAY_NAMES.map((name, row) => (
            <li key={row}>{name}</li>
          ))}
        </ol>
        <div className="usage-heat__cells" role="img" aria-label={`${heading}，每格一天`}>
          {map.weeks.flatMap((week, column) =>
            week.map((cell, row) =>
              cell === null ? (
                <i key={`${String(column)}-${String(row)}`} className="usage-heat__cell is-later" />
              ) : (
                <i
                  key={cell.date}
                  className={`usage-heat__cell level-${String(cell.level)}`}
                  title={cell.title}
                />
              ),
            ),
          )}
        </div>
      </div>
      <dl className="usage-facts">
        {factsOf(report).map((fact) => (
          <div key={fact.label}>
            <dt>{fact.label}</dt>
            <dd>{fact.value}</dd>
          </div>
        ))}
      </dl>
    </section>
  );
}
