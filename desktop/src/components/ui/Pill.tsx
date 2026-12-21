/**
 * [INPUT] 无项目内依赖
 * [OUTPUT]
 * - Pill / PillTone: 状态小标签与它的语气
 * [POS] 状态标签。一个词的状态说明：好、需要留意、提示、或只是中性的。
 */

import type { ReactNode } from 'react';

export type PillTone = 'good' | 'warn' | 'info' | 'muted';

export function Pill({ tone = 'muted', children }: { tone?: PillTone; children: ReactNode }) {
  return <span className={`pill pill--${tone}`}>{children}</span>;
}
