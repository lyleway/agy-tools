/**
 * [INPUT]
 * - components/ContextCard::ContextCard (POS: 上下文详情卡片)
 * - components/ui/ContextRing::ContextRing (POS: 上下文环)
 * - domain/context::ContextGauge (POS: 上下文用量语义)
 * [OUTPUT]
 * - ContextChip: 标题栏上的上下文芯片
 * [POS] 上下文芯片。标题栏里的小环加占比，点开是详情卡片；环与占比随用量变色。
 */

import { useCallback, useRef, useState } from 'react';
import type { ContextGauge } from '../domain/context';
import { ContextCard } from './ContextCard';
import { ContextRing } from './ui/ContextRing';

export function ContextChip({ gauge }: { gauge: ContextGauge }) {
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const close = useCallback(() => {
    setOpen(false);
  }, []);
  const hint = `上下文已用 ${gauge.percent}%，查看详情`;
  return (
    <div className="context" ref={root}>
      <button
        type="button"
        className={`chip chip--button context__chip tone-${gauge.tone}`}
        aria-expanded={open}
        aria-haspopup="dialog"
        aria-label={hint}
        title={hint}
        onClick={() => {
          setOpen((was) => !was);
        }}
      >
        <ContextRing fill={gauge.fill} tone={gauge.tone} />
        <span className="context__percent">{gauge.percent}%</span>
      </button>
      {open && <ContextCard gauge={gauge} anchor={root} onClose={close} />}
    </div>
  );
}
