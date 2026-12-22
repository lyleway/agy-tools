/**
 * How full a session's conversation is: its share of the length agy compacts it at, with the colour
 * and the word that go with it.
 *
 * [INPUT]
 * - domain/session::phaseOf (POS: 会话状态语义)
 * - domain/types::Session (POS: 领域类型)
 * [OUTPUT]
 * - contextOf: 运行中会话的上下文读数；会话没在运行或 agy 还没说压缩长度时为空
 * - wan: 词元数按「万」写成的文案
 * - ContextGauge / ContextTone: 读数与色调的类型
 * [POS] 上下文用量语义。把会话占用的上下文读成占比、色调、状态词、距压缩线的距离与占模型窗口的份额；
 *       占比的分界与终端 HUD 一致。
 */

import { phaseOf } from './session';
import type { Session } from './types';
import { fixed, rounded } from './usageFormat';

export type ContextTone = 'good' | 'warn' | 'low';

/** From these shares of the length agy compacts at, the context turns yellow and red; the HUD's. */
const CAUTION_SHARE = 0.6;
const DANGER_SHARE = 0.85;
const TOKENS_PER_WAN = 10_000;
/** A distance below this reads 0.0万: the context is at the length, not short of it or beyond. */
const AT_THE_LENGTH = TOKENS_PER_WAN / 20;

export interface ContextGauge {
  /** Of the length agy compacts at; above 1 once the conversation has outgrown it. */
  share: number;
  /** `share` as a whole percent, which may pass 100. */
  percent: number;
  /** How much of a ring or a bar to fill: `share` held to 0..1. */
  fill: number;
  tone: ContextTone;
  /** One word for how full it is. */
  level: string;
  used: number;
  compactsAt: number;
  /** Tokens short of the length; 0 at it or beyond it. */
  left: number;
  /** Tokens beyond the length; 0 at it or short of it. */
  over: number;
  /** The model's whole window, 0 when agy does not say. */
  modelWindow: number;
  /** `used` against the model's whole window; null when agy does not say. */
  windowShare: number | null;
}

function levelOf(share: number, over: number): Pick<ContextGauge, 'tone' | 'level'> {
  if (over > 0) return { tone: 'low', level: '已超线' };
  if (share >= DANGER_SHARE) return { tone: 'low', level: '快满了' };
  if (share >= CAUTION_SHARE) return { tone: 'warn', level: '注意' };
  return { tone: 'good', level: '充裕' };
}

/** The reading of a running session's context; null until agy has said the length it compacts at. */
export function contextOf(session: Session): ContextGauge | null {
  const context = session.status?.context;
  if (phaseOf(session) !== 'running' || !context || context.compacts_at <= 0) return null;
  const { used, compacts_at: compactsAt, window: modelWindow } = context;
  const share = used / compactsAt;
  const gap = compactsAt - used;
  const atLength = Math.abs(gap) < AT_THE_LENGTH;
  const left = atLength ? 0 : Math.max(gap, 0);
  const over = atLength ? 0 : Math.max(-gap, 0);
  return {
    share,
    percent: rounded(share * 100, 0),
    fill: Math.min(share, 1),
    ...levelOf(share, over),
    used,
    compactsAt,
    left,
    over,
    modelWindow,
    windowShare: modelWindow > 0 ? used / modelWindow : null,
  };
}

/** A count of tokens in tens of thousands, to a tenth: the way the HUD writes it too. */
export function wan(tokens: number): string {
  return `${fixed(tokens / TOKENS_PER_WAN, 1)}万`;
}
