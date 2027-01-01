/**
 * [INPUT]
 * - components/ui/useDismiss::useDismiss (POS: 浮层收起)
 * - domain/context::ContextGauge, wan (POS: 上下文用量语义)
 * [OUTPUT]
 * - ContextCard: 上下文详情卡片
 * [POS] 上下文详情卡片。已用与压缩线的长度、占自动压缩线的占比进度条、离压缩线的距离与占模型
 *       窗口的份额。
 */

import type { RefObject } from 'react';
import { wan, type ContextGauge } from '../domain/context';
import { useDismiss } from './ui/useDismiss';

function distanceRow(gauge: ContextGauge): { label: string; value: string } {
  if (gauge.over > 0) return { label: '已超自动压缩线', value: wan(gauge.over) };
  if (gauge.left > 0) return { label: '距自动压缩线', value: `还差 ${wan(gauge.left)}` };
  return { label: '自动压缩线', value: '已到' };
}

interface ContextCardProps {
  gauge: ContextGauge;
  /** What the card belongs to: pressing on it is not pressing outside the card. */
  anchor: RefObject<HTMLElement | null>;
  onClose: () => void;
}

export function ContextCard({ gauge, anchor, onClose }: ContextCardProps) {
  useDismiss(anchor, onClose);
  const distance = distanceRow(gauge);
  return (
    <div className={`context-card tone-${gauge.tone}`} role="dialog" aria-label="上下文用量">
      <div className="context-card__head">
        <span className="context-card__title">上下文</span>
        <span className="context-card__level">{gauge.level}</span>
      </div>
      <div className="context-card__figures">
        <strong className="context-card__used">{wan(gauge.used)}</strong>
        <span className="context-card__line">/ {wan(gauge.compactsAt)}</span>
        <span className="context-card__share">
          <span className="context-card__share-label">占自动压缩线</span>
          <span className="context-card__percent">{gauge.percent}%</span>
        </span>
      </div>
      <div className="context-card__meter">
        <div
          className="context-card__track"
          role="progressbar"
          aria-label="占自动压缩线的比例"
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={Math.min(gauge.percent, 100)}
        >
          <div className="context-card__fill" style={{ width: `${gauge.fill * 100}%` }} />
        </div>
        {gauge.over > 0 && <span className="context-card__over">+{wan(gauge.over)}</span>}
      </div>
      <dl className="context-card__rows">
        <div className="context-card__row">
          <dt>{distance.label}</dt>
          <dd>{distance.value}</dd>
        </div>
        {gauge.windowShare !== null && (
          <div className="context-card__row">
            <dt>占模型窗口</dt>
            <dd>
              {(gauge.windowShare * 100).toFixed(1)}% · 共 {wan(gauge.modelWindow)}
            </dd>
          </div>
        )}
      </dl>
      <p className="context-card__note">agy 默认在这个长度附近自动压缩早期对话。</p>
    </div>
  );
}
