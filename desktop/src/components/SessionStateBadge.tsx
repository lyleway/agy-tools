/**
 * [INPUT]
 * - components/ui/WaveBars::WaveBars (POS: 运行指示)
 * - domain/session::displayStateOf, statePresentation (POS: 会话状态语义)
 * - domain/types::Session (POS: 领域类型)
 * [OUTPUT]
 * - SessionStateBadge: 统一的会话状态徽章
 * [POS] 会话状态徽章。干活时呈现三柱律动动画，等用户处理或出错时呈现一个彩色圆点；标题栏附带状态文字，
 *       侧栏里圆点也带文字（只有颜色说不清是什么）；空闲、已停止时不显示任何标记或文字。
 */

import { displayStateOf, statePresentation } from '../domain/session';
import type { Session } from '../domain/types';
import { WaveBars } from './ui/WaveBars';

export function SessionStateBadge({ session, compact = false }: { session: Session; compact?: boolean }) {
  const { label, tone, mark } = statePresentation(session);
  if (mark === 'none') return null;
  return (
    <span
      className={`session-state session-state--${tone}${compact ? ' is-compact' : ''}`}
      data-state={displayStateOf(session)}
      role={compact ? 'status' : undefined}
      aria-label={compact ? label : undefined}
      title={compact ? label : undefined}
    >
      {mark === 'waves' ? <WaveBars /> : <span className="dot" />}
      {(!compact || mark === 'dot') && <span className="session-state__label">{label}</span>}
    </span>
  );
}
