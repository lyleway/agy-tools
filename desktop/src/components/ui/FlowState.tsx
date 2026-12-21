/**
 * [INPUT]
 * - components/ui/Icon::Icon (POS: 图标)
 * - components/ui/Spinner::Spinner (POS: 加载指示)
 * [OUTPUT]
 * - FlowBusy / FlowOutcome: 流程进行中与流程结局的居中提示
 * [POS] 流程状态。对话框里一个多步流程的居中提示：正在做什么，或做成了、没做成。
 */

import type { ReactNode } from 'react';
import { Icon } from './Icon';
import { Spinner } from './Spinner';

export function FlowBusy({ text, hint }: { text: string; hint?: string }) {
  return (
    <div className="flow-state">
      <Spinner />
      <p>{text}</p>
      {hint && <p className="faint">{hint}</p>}
    </div>
  );
}

export function FlowOutcome({
  tone,
  title,
  detail,
  children,
}: {
  tone: 'good' | 'low';
  title: string;
  detail?: string;
  children?: ReactNode;
}) {
  return (
    <div className="flow-state">
      <span className={`flow-state__icon tone-${tone}`}>
        <Icon name={tone === 'good' ? 'check' : 'alert'} size={22} />
      </span>
      <p className="flow-state__title">{title}</p>
      {detail !== undefined && <p className="muted">{detail}</p>}
      {children}
    </div>
  );
}
