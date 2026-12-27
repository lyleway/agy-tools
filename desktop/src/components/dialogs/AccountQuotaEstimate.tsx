/**
 * [INPUT]
 * - components/ui/Icon::Icon (POS: 图标)
 * - domain/format::localPart (POS: 文案格式化)
 * - domain/quotaEstimates::QUOTA_WINDOW_LABEL, QUOTA_WINDOW_NAMES, quotaFormula, quotaSourceLabel,
 *   quotaWeight, quotaWindowDetail, quotaWindowValue (POS: 额度估算的读法)
 * - domain/types::Account (POS: 领域类型)
 * - domain/usage::UsageQuotaEstimate, UsageQuotaModel (POS: 用量报告的数据)
 * - state/accounts::useAccounts (POS: 账号状态仓库)
 * [OUTPUT]
 * - AccountQuotaEstimate: 账号卡片里的实验性额度估算行
 * [POS] 账号额度估算。Google AI Pro 账号卡片里的实验性参考：每个已校准模型 5 小时、每周与
 *       每月（外推）的折算 tokens，悬停给出加权额度、范围、公式与校准来源；其他套餐不显示。
 */

import type { Account } from '../../domain/types';
import type { UsageQuotaEstimate, UsageQuotaModel } from '../../domain/usage';
import { localPart } from '../../domain/format';
import {
  QUOTA_WINDOW_LABEL,
  QUOTA_WINDOW_NAMES,
  quotaFormula,
  quotaSourceLabel,
  quotaWeight,
  quotaWindowDetail,
  quotaWindowValue,
} from '../../domain/quotaEstimates';
import { useAccounts } from '../../state/accounts';
import { Icon } from '../ui/Icon';

function shortLabel(label: string): string {
  return label.replace('Gemini 4 ', 'Gemini ');
}

function isPro(account: Account): boolean {
  const tier = `${account.tier?.id ?? ''} ${account.tier?.name ?? ''}`.toLowerCase();
  return tier.includes('pro');
}

function modelTitle(model: UsageQuotaModel, quota: UsageQuotaEstimate): string {
  const lines = [
    `${shortLabel(model.label)} · 每 token 权重 ${quotaWeight(model.weight)}（Gemini Neon = 1.00）`,
    ...QUOTA_WINDOW_NAMES.map(
      (window) => `${QUOTA_WINDOW_LABEL[window]}：${quotaWindowDetail(model.windows[window])}`,
    ),
    quotaFormula(quota),
    `${quotaSourceLabel(quota)}；非官方实验性估算`,
  ];
  return lines.join('\n');
}

export function AccountQuotaEstimate({ account }: { account: Account }) {
  const quota = useAccounts((state) => state.snapshot?.quota_estimates);
  if (quota === undefined || !isPro(account)) return null;
  const models = quota.models.filter(
    (model) =>
      model.windows['5h'].raw !== null ||
      model.windows.week.raw !== null ||
      model.windows.month.raw !== null,
  );
  if (models.length === 0) return null;
  const name = localPart(account.email);
  return (
    <section className="account-quota-estimate" aria-label={`${name} 的额度估算`}>
      <div className="account-quota-estimate__head">
        <span className="account-quota-estimate__title">
          <Icon name="spark" size={12} />
          实验性额度估算
          <span className="account-quota-estimate__plan">每账号 · {quota.plan}</span>
        </span>
        <span
          className="account-quota-estimate__badge"
          title={`${quotaFormula(quota)}；${quotaSourceLabel(quota)}`}
        >
          非官方
        </span>
      </div>
      <div className="account-quota-estimate__models">
        {models.map((model) => (
          <div
            key={model.id}
            className="account-quota-estimate__model"
            title={modelTitle(model, quota)}
          >
            <span className="account-quota-estimate__name">{shortLabel(model.label)}</span>
            {QUOTA_WINDOW_NAMES.map((window) => (
              <span key={window} className="account-quota-estimate__window">
                <span className="account-quota-estimate__label">{QUOTA_WINDOW_LABEL[window]}</span>
                <span className="account-quota-estimate__value">
                  {quotaWindowValue(model.windows[window])}
                </span>
              </span>
            ))}
          </div>
        ))}
      </div>
      <p className="account-quota-estimate__note">
        按本机已归因样本拟合，数字为折算 tokens；月为周×30/7 外推，仅已校准模型。
      </p>
    </section>
  );
}