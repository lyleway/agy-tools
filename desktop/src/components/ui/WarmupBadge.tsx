/**
 * [INPUT]
 * - components/ui/Pill::Pill (POS: 状态标签)
 * - domain/warmup::WARMUP_LABELS, WARMUP_TONES, warmupTitle (POS: 每周额度预热状态)
 * - domain/types::WarmupState (POS: 领域类型)
 * [OUTPUT]
 * - WarmupBadge: 预热状态标签
 * [POS] 预热状态标签。把核心的待预热/预热中/已自动预热显示成一枚小标签，附上悬停说明；没有状态时不渲染。
 */

import { WARMUP_LABELS, WARMUP_TONES, warmupTitle } from '../../domain/warmup';
import type { WarmupState } from '../../domain/types';
import { Pill } from './Pill';

export function WarmupBadge({ state, now }: { state?: WarmupState | null; now: number }) {
  if (!state) return null;
  return (
    <span className="warmup-badge" title={warmupTitle(state, now)}>
      <Pill tone={WARMUP_TONES[state.status]}>{WARMUP_LABELS[state.status]}</Pill>
    </span>
  );
}
