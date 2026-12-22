/**
 * [INPUT]
 * - domain/usage::UsageReport (POS: 用量报告的数据)
 * - domain/usageFormat::share, tokens (POS: 用量数字的写法)
 * - domain/usageModels::modelRows (POS: 用量报告里的模型列表)
 * [OUTPUT]
 * - UsageModels: 模型用量列表
 * [POS] 用量的模型列表。每行：模型名、占比条、tokens 与份额，悬停给出请求数、缓存、响应与估算费用；
 *       这段时间没有用过任何模型时，卡片仍在原处，只说一句没有。
 */

import type { UsageReport } from '../../domain/usage';
import { share, tokens } from '../../domain/usageFormat';
import { modelRows } from '../../domain/usageModels';

export function UsageModels({ report }: { report: UsageReport }) {
  const rows = modelRows(report);
  return (
    <section className="usage-card usage-models" aria-label="模型">
      <header className="usage-card__head">
        <h3 className="usage-card__title">模型</h3>
      </header>
      {rows.length === 0 ? (
        <p className="usage-card__empty">这段时间没有用过模型</p>
      ) : (
        <ul className="usage-models__list">
          {rows.map((row, index) => (
            // Two models may share a name; their place in the ranking tells them apart.
            <li
              key={`${String(index)} ${row.label}`}
              className="usage-model"
              title={`${row.label}：${row.detail}`}
            >
              <span className="usage-model__name">
                <i className={`usage-model__dot usage-family--${row.family}`} aria-hidden="true" />
                <span>{row.label}</span>
              </span>
              <span className="usage-model__track" aria-hidden="true">
                <span
                  className={`usage-model__fill usage-family--${row.family}`}
                  style={{ width: `${String(row.share * 100)}%` }}
                />
              </span>
              <span className="usage-model__tokens">{tokens(row.tokens)}</span>
              <span className="usage-model__share">{share(row.share)}</span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
