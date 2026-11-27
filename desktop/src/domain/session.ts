/**
 * What a session looks like to the user: where it is in its life and which account it is on.
 *
 * [INPUT]
 * - domain/format::folderName (POS: 文案格式化)
 * - domain/types::AUTO, Session, SessionState (POS: 领域类型)
 * [OUTPUT]
 * - phaseOf / displayStateOf / statePresentation / sessionTitle / currentAccount / isRotating / modeLabel /
 *   connectionProblemOf / needsLiveAccountSwitch
 * [POS] 会话状态语义。会话对用户呈现的状态：处于生命周期的哪一段、当前用的是哪个账号。
 */

import { folderName } from './format';
import { AUTO } from './types';
import type { ConnectionProblem, Session, SessionState } from './types';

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
  return session.status?.account || (session.account === AUTO ? '' : session.account);
}

export function isRotating(session: Session): boolean {
  return session.account === AUTO;
}

export function modeLabel(session: Session): string {
  return isRotating(session) ? '自动轮换' : '固定账号';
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

export function effectiveModelOf(session: Session): string {
  return session.status?.model || session.model;
}

export function effectivePermissionModeOf(session: Session): string {
  return session.status?.permission_mode || session.permissionMode || 'default';
}

export function effectiveThoughtLevelOf(session: Session): string {
  return session.status?.thought_level || session.thoughtLevel || '';
}

/** Whether applying `targetAccount` on a live session requires replacing the underlying account process. */
export function needsLiveAccountSwitch(session: Session, targetAccount: string): boolean {
  const active = currentAccount(session);
  if (targetAccount === AUTO) {
    return phaseOf(session) === 'exhausted' || connectionProblemOf(session) === 'auth' || active === '';
  }
  return targetAccount !== active;
}
