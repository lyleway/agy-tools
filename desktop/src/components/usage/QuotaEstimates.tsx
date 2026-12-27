/**
 * [INPUT]
 * - domain/quotaEstimates::QUOTA_WINDOW_HELP, QUOTA_WINDOW_LABEL, QUOTA_WINDOW_NAMES,
 *   quotaFormula, quotaSourceLabel, quotaWeight, quotaWindowDetail, quotaWindowExact,
 *   quotaWindowValue (POS: 额度估算的读法)
 * - domain/usage::UsageQuotaModel, UsageQuotaWindow, UsageQuotaWindowName, UsageReport
 *   (POS: 用量报告的数据)
 * [OUTPUT]
 * - QuotaEstimates: 实验性每账号额度估算表
 * [POS] 额度估算。用量面板里的实验性参考表：按已校准模型列出 5 小时、每周与外推每月的
 *       raw token 估算，悬停给加权额度与范围，并明确标注非官方、仅部分模型已校准。
 */

import type { UsageQuotaEstimate, UsageQuotaModel, UsageQuotaWindowName, UsageReport } from '../../domain/usage';
import {
  QUOTA_WINDOW_HELP,
  QUOTA_WINDOW_LABEL,
  QUOTA_WINDOW_NAMES,
  quotaFormula,
  quotaSourceLabel,
  quotaWeight,
  quotaWindowDetail,
  quotaWindowExact,
  quotaWindowValue,
} from '../../domain/quotaEstimates';
import { Icon } from '../ui/Icon';

function Cell({
  model,
  window,
}: {
  model: UsageQuotaModel;
  window: UsageQuotaWindowName;
}) {
  const value = model.windows[window];
  return (
    <td
      className={value.raw === null ? 'usage-quota__value is-empty' : 'usage-quota__value'}
      title={`${model.label} · ${QUOTA_WINDOW_LABEL[window]}：${quotaWindowDetail(value)}`}
      aria-label={`${model.label} ${QUOTA_WINDOW_LABEL[window]} ${quotaWindowExact(value)}`}
    >
      <span className="usage-quota__number">{quotaWindowValue(value)}</span>
    </td>
  );
}

function Row({ model }: { model: UsageQuotaModel }) {
  return (
    <tr className="usage-quota-row">
      <th
        scope="row"
        className="usage-quota__model"
        title={`每 token 消耗权重 ${quotaWeight(model.weight)}（Gemini Neon = 1.00）`}
      >
        <span className="usage-quota__name">{model.label}</span>
      </th>
      <td className="usage-quota__weight">{quotaWeight(model.weight)}</td>
      {QUOTA_WINDOW_NAMES.map((window) => (
        <Cell key={window} model={model} window={window} />
      ))}
    </tr>
  );
}

export function QuotaEstimates({ report }: { report: UsageReport }) {
  const quota: UsageQuotaEstimate = report.quota_estimates;
  return (
    <section className="usage-card usage-quota" aria-label="额度估算">
      <header className="usage-card__head">
        <h3 className="usage-card__title">额度估算</h3>
        <span
          className="usage-quota__badge"
          title="按本机归因用量与额度百分比拟合的实验性估算，不是 Google 官方额度"
        >
          <Icon name="info" size={11} />
          实验性 · 每账号
        </span>
      </header>
      {quota.models.length === 0 ? (
        <p className="usage-card__empty">还没有可估算额度的模型样本</p>
      ) : (
        <>
          <table className="usage-quota__table">
            <caption className="usage-quota__caption">
              每账号各模型 5 小时、每周和每月（外推）的估算额度
            </caption>
            <thead>
              <tr>
                <th scope="col" className="usage-quota__model-head">
                  模型
                </th>
                <th scope="col" className="usage-quota__weight-head" title="每 token 消耗权重（Gemini Neon = 1.00）">
                  权重
                </th>
                {QUOTA_WINDOW_NAMES.map((window) => (
                  <th key={window} scope="col" className="usage-quota__window" title={QUOTA_WINDOW_HELP[window]}>
                    {QUOTA_WINDOW_LABEL[window]}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {quota.models.map((model) => (
                <Row key={model.id} model={model} />
              ))}
            </tbody>
          </table>
          <p className="usage-quota__note">
            <Icon name="info" size={12} />
            <span>
              非官方估算：{quota.plan} · {quotaSourceLabel(quota)}；每月为每周 × 30/7 外推。
            </span>
          </p>
          <p className="usage-quota__note">
            <Icon name="spark" size={12} />
            <span>
              {quotaFormula(quota)}；按各模型已归因用量中的缓存与输出占比折算 tokens。
              {quota.uncalibrated.length > 0 &&
                ` 其他模型尚未校准：${quota.uncalibrated.join('、')}。`}
            </span>
          </p>
        </>
      )}
    </section>
  );
}