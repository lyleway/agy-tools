/**
 * What a session looks like to the user: where it is in its life and which account it is on.
 *
 * [INPUT]
 * - domain/format::folderName (POS: 文案格式化)
 * - domain/rotation::autoGroup (POS: 轮换分组)
 * - domain/types::Session, SessionState (POS: 领域类型)
 * [OUTPUT]
 * - phaseOf / displayStateOf / statePresentation: 会话处于生命周期的哪一段；显示状态；是否在跑及其文案与色调
 * - sessionTitle / currentAccount: 会话标题（核心报告的优先，否则用文件夹名）；会话此刻在用的账号
 * - isRotating / modeLabel: 会话是否按轮换分组自动换号；「固定账号」或「自动轮换 · 分组名」的标签
 * - connectionProblemOf: 核心报告且用户没有忽略的连接问题
 * - reportsQuotaLimit: 一次状态汇报是否带来新的额度用尽消息
 * - Phase / DisplayState / StateTone / StatePresentation: 状态与呈现的类型
 * [POS] 会话状态语义。会话对用户呈现的状态：处于生命周期的哪一段、固定账号还是自动轮换、当前用的是哪个账号。
 */

import { folderName } from './format';
import { autoGroup } from './rotation';
import type { ConnectionProblem, Session, SessionState, SessionStatus } from './types';

export type Phase = SessionState | 'ended';
export type DisplayState = Exclude<Phase, 'running'> | 'busy' | 'idle';
export type StateTone = 'good' | 'muted';

export interface StatePresentation {
  state: 'running' | 'stopped';
  label: string;
  tone: StateTone;
  running: boolean;
}

const RUNNING_PRESENTATION: StatePresentation = {
  state: 'running',
  label: '运行中',
  tone: 'good',
  running: true,
};

const STOPPED_PRESENTATION: StatePresentation = {
  state: 'stopped',
  label: '已停止',
  tone: 'muted',
  running: false,
};

export function phaseOf(session: Session): Phase {
  if (session.status?.state === 'failed') return 'failed';
  if (session.exitCode !== undefined) return 'ended';
  return session.status?.state ?? 'starting';
}

export function displayStateOf(session: Session): DisplayState {
  const phase = phaseOf(session);
  if (phase !== 'running') return phase;
  return session.status?.activity === 'busy' ? 'busy' : 'idle';
}

export function statePresentation(session: Session): StatePresentation {
  const display = displayStateOf(session);
  return display === 'busy' || display === 'switching' ? RUNNING_PRESENTATION : STOPPED_PRESENTATION;
}

export function sessionTitle(session: Session): string {
  const reported = session.status?.title?.trim() ?? '';
  return reported !== '' ? reported : folderName(session.cwd);
}

/** The account the session is on right now; empty while auto rotation has not chosen one. */
export function currentAccount(session: Session): string {
  return session.status?.account || (isRotating(session) ? '' : session.account);
}

export function isRotating(session: Session): boolean {
  return autoGroup(session.account) !== null;
}

export function modeLabel(session: Session): string {
  const group = autoGroup(session.account);
  return group === null ? '固定账号' : `自动轮换 · ${group}`;
}

/**
 * Whether `status` brings news that a quota ran out, which `before` (what the session reported
 * last) did not: the session is stuck at the limit or moving on from it. The core writes the limit
 * to the quota cache before it says so, so what the quota views show is out of date from here on.
 * A report that repeats the last one, or only tells the session is busy again, is no news.
 */
export function reportsQuotaLimit(status: SessionStatus, before: SessionStatus | null): boolean {
  const atLimit = status.state === 'exhausted' || status.state === 'switching';
  return atLimit && (status.state !== before?.state || status.message !== before.message);
}

/** Active connection problem reported by core status, unless the user dismissed this incident. */
export function connectionProblemOf(session: Session): ConnectionProblem | null {
  const problem = session.status?.connection_problem;
  if (!problem) return null;
  const at = session.status?.connection_problem_at ?? 0;
  if (session.dismissedProblemAt !== undefined && session.dismissedProblemAt === at) {
    return null;
  }
  return problem;
}
