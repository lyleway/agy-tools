/**
 * [INPUT]
 * - domain/usage::PERIOD_TITLE, UsageReport, UsageTotals (POS: 用量报告的数据)
 * - domain/usageFormat::count, percent, seconds, speed, tokenParts, tokens (POS: 用量数字的写法)
 * - domain/usageNotes::periodRange (POS: 用量报告的文案)
 * - domain/usageParts::partsOf (POS: 用量的构成)
 * [OUTPUT]
 * - UsageSummary: 这段时间的总用量
 * [POS] 用量总览。左边是一个大数字（tokens）与它的构成条，右边是四个一眼能懂的指标；这段时间没有用量时
 *       只说一句没有，不摆一排「—」。
 */

import { PERIOD_TITLE } from '../../domain/usage';
import type { UsageReport, UsageTotals } from '../../domain/usage';
import { count, percent, seconds, speed, tokenParts, tokens } from '../../domain/usageFormat';
import { periodRange } from '../../domain/usageNotes';
import { partsOf } from '../../domain/usageParts';

interface Indicator {
  label: string;
  value: string;
  unit: string;
  hint: string;
}

function indicatorsOf(usage: UsageTotals): Indicator[] {
  const speedText = speed(usage.tokens_per_second);
  return [
    {
      label: '请求次数',
      value: count(usage.requests),
      unit: '次',
      hint: '向模型发出的请求总数；一轮对话里往往有很多次',
    },
    {
      label: '命中缓存',
      value: percent(usage.cache_hit),
      unit: '',
      hint: '读取的内容里直接取自缓存的比例，越高越省',
    },
    {
      label: '平均响应',
      value: seconds(usage.first_text_wait_seconds),
      unit: '',
      hint: '从发出请求到模型写出第一个字的平均等待',
    },
    {
      label: '生成速度',
      value: speedText,
      unit: usage.tokens_per_second === null ? '' : 'tokens/秒',
      hint: '模型写出内容的平均速度，思考过程也算在内',
    },
  ];
}

function Composition({ usage }: { usage: UsageTotals }) {
  const parts = partsOf(usage);
  const description = parts.map((part) => `${part.name} ${tokens(part.tokens)}`).join('，');
  return (
    <>
      <div className="usage-bar" role="img" aria-label={`构成：${description}`}>
        {parts
          .filter((part) => part.tokens > 0)
          .map((part) => (
            <span
              key={part.key}
              className={`usage-bar__part usage-part--${part.key}`}
              style={{ flexGrow: part.tokens }}
              title={`${part.name}：${part.hint}`}
            />
          ))}
      </div>
      <ul className="usage-legend">
        {parts.map((part) => (
          <li key={part.key} title={part.hint}>
            <i className={`usage-legend__dot usage-part--${part.key}`} aria-hidden="true" />
            <span>{part.name}</span>
            <b>{tokens(part.tokens)}</b>
          </li>
        ))}
      </ul>
    </>
  );
}

export function UsageSummary({ report }: { report: UsageReport }) {
  const { usage } = report;
  const title = PERIOD_TITLE[report.period];
  if (usage.requests === 0) {
    return (
      <section className="usage-summary is-quiet" aria-label={`${title}的用量`}>
        <div className="usage-hero">
          <p className="usage-hero__label">{title}</p>
          <p className="usage-hero__quiet">没有用量记录</p>
          <p className="usage-hero__hint">换个时间范围，或者用 agy 聊几句之后再来看</p>
        </div>
      </section>
    );
  }

  const total = tokenParts(usage.tokens);
  const range = periodRange(report);
  return (
    <section className="usage-summary" aria-label={`${title}的用量`}>
      <div className="usage-hero">
        <p className="usage-hero__label">
          <span>{title}</span>
          {range !== '' && <span className="usage-hero__range">{range}</span>}
        </p>
        <p className="usage-hero__value" title={`${count(usage.tokens)} tokens`}>
          <span className="usage-hero__number">{total.value}</span>
          {total.unit !== '' && <span className="usage-hero__unit">{total.unit}</span>}
          <span className="usage-hero__tokens">tokens</span>
        </p>
        <Composition usage={usage} />
      </div>
      <dl className="usage-kpis">
        {indicatorsOf(usage).map((item) => (
          <div key={item.label} className="usage-kpi" title={item.hint}>
            <dt>{item.label}</dt>
            <dd>
              <span className="usage-kpi__value">{item.value}</span>
              {item.unit !== '' && <span className="usage-kpi__unit">{item.unit}</span>}
            </dd>
          </div>
        ))}
      </dl>
    </section>
  );
}
