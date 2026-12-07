/**
 * [INPUT]
 * - components/ui/WaveBars::WaveBars (POS: 运行指示)
 * - domain/session::statePresentation (POS: 会话状态语义)
 * - domain/types::Session (POS: 领域类型)
 * [OUTPUT]
 * - SessionStateBadge: 统一的会话运行状态徽章
 * [POS] 会话状态徽章。仅在会话运行中时呈现三柱律动动画（标题栏附带「运行中」文字）；已停止时不显示任何标记或文字。
 */

import { statePresentation } from '../domain/session';
import type { Session } from '../domain/types';
import { WaveBars } from './ui/WaveBars';

export function SessionStateBadge({ session, compact = false }: { session: Session; compact?: boolean }) {
  const presentation = statePresentation(session);
  if (!presentation.running) return null;
  return (
    <span
      className={`session-state session-state--${presentation.tone}${compact ? ' is-compact' : ''}`}
      data-state={presentation.state}
      role={compact ? 'status' : undefined}
      aria-label={compact ? presentation.label : undefined}
      title={compact ? presentation.label : undefined}
    >
      <WaveBars />
      {!compact && <span className="session-state__label">{presentation.label}</span>}
    </span>
  );
}
