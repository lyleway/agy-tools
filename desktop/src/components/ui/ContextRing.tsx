/**
 * [INPUT]
 * - domain/context::ContextTone (POS: 上下文用量语义)
 * [OUTPUT]
 * - ContextRing: 上下文环
 * [POS] 上下文环。按占比填充、按色调着色的小圆环，标题栏与侧栏共用。
 */

import type { ContextTone } from '../../domain/context';

const STROKE = 2.5;

interface ContextRingProps {
  /** How much of the ring is filled, 0..1. */
  fill: number;
  tone: ContextTone;
  size?: number;
}

export function ContextRing({ fill, tone, size = 14 }: ContextRingProps) {
  const center = size / 2;
  const radius = center - STROKE / 2;
  const length = 2 * Math.PI * radius;
  return (
    <svg
      className={`context-ring tone-${tone}`}
      width={size}
      height={size}
      viewBox={`0 0 ${size} ${size}`}
      aria-hidden="true"
    >
      <circle className="context-ring__track" cx={center} cy={center} r={radius} />
      {fill > 0 && (
        <circle
          className="context-ring__fill"
          cx={center}
          cy={center}
          r={radius}
          strokeDasharray={`${length * fill} ${length}`}
          transform={`rotate(-90 ${center} ${center})`}
        />
      )}
    </svg>
  );
}
