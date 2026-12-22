/**
 * [INPUT]
 * - components/ui/Button::Button (POS: 按钮)
 * - components/ui/Dialog::Dialog (POS: 对话框外壳)
 * - components/ui/FlowState::FlowBusy, FlowOutcome (POS: 流程状态)
 * - components/ui/Icon::Icon (POS: 图标)
 * - components/usage/UsagePanel::UsagePanel (POS: 用量面板)
 * - domain/usage::UsageReport (POS: 用量报告的数据)
 * - domain/usageNotes::costNote, emptiness (POS: 用量报告的文案)
 * - state/ui::useUi (POS: 界面状态)
 * - state/usage::useUsage (POS: 用量统计)
 * [OUTPUT]
 * - UsageDialog: 用量统计对话框
 * [POS] 用量统计对话框。打开时先显示上次读到的数字、同时在后台重新读取；第一次读取显示进度（占位与面板
 *       差不多高，数字到来时对话框不跳动），读取失败而没有任何数字时给出原因和重试；整份历史都没有用量时
 *       说明为什么。费用只在页脚，写明是估算。
 */

import type { ReactNode } from 'react';
import type { UsageReport } from '../../domain/usage';
import { costNote, emptiness } from '../../domain/usageNotes';
import { useUi } from '../../state/ui';
import { useUsage } from '../../state/usage';
import { Button } from '../ui/Button';
import { Dialog } from '../ui/Dialog';
import { FlowBusy, FlowOutcome } from '../ui/FlowState';
import { Icon } from '../ui/Icon';
import { UsagePanel } from '../usage/UsagePanel';

function Nothing({ title, detail }: { title: string; detail: string }) {
  return (
    <div className="flow-state">
      <span className="flow-state__icon tone-none">
        <Icon name="chart" size={22} />
      </span>
      <p className="flow-state__title">{title}</p>
      <p className="muted">{detail}</p>
    </div>
  );
}

function CostNote({ report }: { report: UsageReport }) {
  const cost = costNote(report);
  if (cost === null) return null;
  return (
    <p className="dialog__foot-note usage-cost">
      <b>{cost.amount}</b>
      <span>{cost.why}</span>
    </p>
  );
}

export function UsageDialog({ inert }: { inert: boolean }) {
  const close = useUi((state) => state.close);
  const reports = useUsage((state) => state.reports);
  const period = useUsage((state) => state.period);
  const failure = useUsage((state) => state.failure);
  const loading = useUsage((state) => state.loading);
  const load = useUsage((state) => state.load);

  const report = reports?.[period];
  const empty = report === undefined ? null : emptiness(report);

  let body: ReactNode;
  if (report === undefined) {
    body =
      failure === '' ? (
        <div className="usage-wait">
          <FlowBusy text="正在读取用量…" hint="第一次要把 agy 保存的对话读一遍，可能要几秒" />
        </div>
      ) : (
        <FlowOutcome tone="low" title="没能读取用量" detail={failure}>
          <Button
            busy={loading}
            icon={<Icon name="refresh" />}
            onClick={() => {
              void load();
            }}
          >
            重试
          </Button>
        </FlowOutcome>
      );
  } else if (empty !== null) {
    body = <Nothing title={empty.title} detail={empty.detail} />;
  } else {
    body = <UsagePanel report={report} />;
  }

  return (
    <Dialog
      title="用量统计"
      width={800}
      inert={inert}
      onClose={close}
      footer={
        <>
          {report !== undefined && empty === null && <CostNote report={report} />}
          <Button variant="primary" onClick={close}>
            完成
          </Button>
        </>
      }
    >
      {body}
    </Dialog>
  );
}
