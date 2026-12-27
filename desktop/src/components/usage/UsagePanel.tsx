/**
 * [INPUT]
 * - components/usage/UsageAccounts::UsageAccounts (POS: 账号用量表)
 * - components/usage/UsageChart::UsageChart (POS: 用量图表)
 * - components/usage/UsageHeatmap::UsageHeatmap (POS: 活跃度热力图)
 * - components/usage/UsageModels::UsageModels (POS: 用量的模型列表)
 * - components/usage/QuotaEstimates::QuotaEstimates (POS: 实验性额度估算表)
 * - components/usage/UsageNotes::UsageNotes (POS: 用量说明)
 * - components/usage/UsageSummary::UsageSummary (POS: 用量总览)
 * - components/usage/UsageToolbar::UsageToolbar (POS: 用量面板的工具栏)
 * - domain/usage::UsageReport (POS: 用量报告的数据)
 * - domain/usageNotes::pendingNote (POS: 用量报告的文案)
 * - state/usage::useUsage (POS: 用量统计)
 * [OUTPUT]
 * - UsagePanel: 一份用量报告的完整面板
 * [POS] 用量面板。时间范围只有一个全局切换，四份报告早已一起读好，切换即时完成；图表按时间范围重新升起，
 *       热力图看的是整段历史，切换时原地不动。
 */

import type { UsageReport } from '../../domain/usage';
import { pendingNote } from '../../domain/usageNotes';
import { useUsage } from '../../state/usage';
import { UsageAccounts } from './UsageAccounts';
import { UsageChart } from './UsageChart';
import { UsageHeatmap } from './UsageHeatmap';
import { QuotaEstimates } from './QuotaEstimates';
import { UsageModels } from './UsageModels';
import { UsageNotes } from './UsageNotes';
import { UsageSummary } from './UsageSummary';
import { UsageToolbar } from './UsageToolbar';

export function UsagePanel({ report }: { report: UsageReport }) {
  const readAt = useUsage((state) => state.readAt);
  const loading = useUsage((state) => state.loading);
  const failure = useUsage((state) => state.failure);
  const load = useUsage((state) => state.load);
  const choosePeriod = useUsage((state) => state.choosePeriod);
  const pending = pendingNote(report);
  return (
    <div className="usage">
      <UsageToolbar
        period={report.period}
        onPeriod={choosePeriod}
        readAt={readAt}
        loading={loading}
        failure={failure}
        onRefresh={() => {
          void load();
        }}
      />
      {pending !== '' && (
        <p className="usage-pending" role="status">
          {pending}
        </p>
      )}
      <UsageSummary report={report} />
      <UsageAccounts report={report} />
      <QuotaEstimates report={report} />
      <UsageChart key={report.period} report={report} />
      <div className="usage__split">
        <UsageModels report={report} />
        <UsageHeatmap report={report} />
      </div>
      <UsageNotes report={report} />
    </div>
  );
}
