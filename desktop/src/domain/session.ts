/**
 * What a session looks like to the user: where it is in its life and which account it is on.
 *
 * [INPUT]
 * - domain/format::folderName (POS: 文案格式化)
 * - domain/rotation::autoGroup (POS: 轮换分组)
 * - domain/types::Session, SessionState (POS: 领域类型)
 * [OUTPUT]
 * - phaseOf / displayStateOf / statePresentation: 会话处于生命周期的哪一段；显示状态；该状态的文案、色调与标记
 * - isWorking / isMidTurn / needsUser: 显示状态里：在干活；在一轮对话中途；等用户处理或出了错
 * - SESSION_NAME_MAX / normalizeSessionName: 自定义会话名的长度上限与规范化
 * - automaticTitle / sessionTitle / currentAccount: 自动标题（核心报告的优先，否则用文件夹名）；
 *   会话标题（自定义名优先，其次自动标题）；会话此刻在用的账号
 * - lastActiveAtOf / recentActivityLabel: 会话最近活跃的时刻与列表里显示的时间文案（活跃中或多久以前）
 * - conversationOf: 会话的对话 id（核心状态里的优先，否则用续接时请求的对话 id）
 * - isRotating / modeLabel: 会话是否按轮换分组自动换号；「固定账号」或「自动轮换 · 分组名」的标签
 * - connectionProblemOf: 核心报告且用户没有忽略的连接问题
 * - reportsQuotaLimit: 一次状态汇报是否带来新的额度用尽消息
 * - Phase / DisplayState / StateTone / StateMark / StatePresentation: 状态与呈现的类型
 * [POS] 会话状态语义。会话对用户呈现的状态：处于生命周期的哪一段、在做什么或在等什么、固定账号还是自动轮换、
 *       当前用的是哪个账号，以及会话标题（自定义名优先，否则用核心报告的标题或目录名）。
 */

import { ageLabel, folderName } from './format';
import { autoGroup } from './rotation';
import type { ConnectionProblem, Session, SessionActivity, SessionState, SessionStatus } from './types';

export type Phase = SessionState | 'ended';
export type DisplayState = Exclude<Phase, 'running'> | SessionActivity;
export type StateTone = 'good' | 'muted' | 'attention' | 'danger';
/** How a state is drawn: moving bars while something works, a dot when the user is wanted. */
export type StateMark = 'waves' | 'dot' | 'none';

export interface StatePresentation {
  label: string;
  tone: StateTone;
  mark: StateMark;
}

const WORKING_PRESENTATION: StatePresentation = { label: '运行中', tone: 'good', mark: 'waves' };
const STOPPED_PRESENTATION: StatePresentation = { label: '已停止', tone: 'muted', mark: 'none' };
const WAITING_TONE = { tone: 'attention', mark: 'dot' } as const;

const PRESENTATIONS: Record<Exclude<DisplayState, 'subagent'>, StatePresentation> = {
  starting: { label: '启动中', tone: 'muted', mark: 'none' },
  idle: { label: '空闲', tone: 'muted', mark: 'none' },
  working: WORKING_PRESENTATION,
  switching: WORKING_PRESENTATION,
  confirm: { label: '待确认', ...WAITING_TONE },
  input: { label: '待输入', ...WAITING_TONE },
  review: { label: '待评审', ...WAITING_TONE },
  error: { label: '出错', tone: 'danger', mark: 'dot' },
  exhausted: STOPPED_PRESENTATION,
  failed: STOPPED_PRESENTATION,
  ended: STOPPED_PRESENTATION,
};

const WORKING: ReadonlySet<DisplayState> = new Set(['working', 'subagent']);
const WAITING: ReadonlySet<DisplayState> = new Set(['confirm', 'input', 'review']);

/** The agent, or a subagent of it, is running. */
export function isWorking(display: DisplayState): boolean {
  return WORKING.has(display);
}

/** A turn is under way, even if it waits for the user: moving the conversation now would cut it off. */
export function isMidTurn(display: DisplayState): boolean {
  return WORKING.has(display) || WAITING.has(display);
}

/** The session waits for the user to approve, answer or review, or went wrong. */
export function needsUser(display: DisplayState): boolean {
  return WAITING.has(display) || display === 'error';
}

export function phaseOf(session: Session): Phase {
  if (session.status?.state === 'failed') return 'failed';
  if (session.exitCode !== undefined) return 'ended';
  return session.status?.state ?? 'starting';
}

export function displayStateOf(session: Session): DisplayState {
  const phase = phaseOf(session);
  if (phase !== 'running') return phase;
  return session.status?.activity ?? 'idle';
}

export function statePresentation(session: Session): StatePresentation {
  const display = displayStateOf(session);
  if (display !== 'subagent') return PRESENTATIONS[display];
  const count = session.status?.subagents ?? 0;
  return { ...WORKING_PRESENTATION, label: count > 0 ? `子代理 ×${count} 运行中` : '子代理运行中' };
}

/** The longest custom session name, in characters. */
export const SESSION_NAME_MAX = 60;

/** The user's name for a session: trimmed and cut to the limit; empty means no custom name. */
export function normalizeSessionName(name: string): string {
  return Array.from(name.trim()).slice(0, SESSION_NAME_MAX).join('');
}

/** The title the core reported, else the folder name, ignoring any custom name. */
export function automaticTitle(session: Session): string {
  const reported = session.status?.title?.trim() ?? '';
  return reported !== '' ? reported : folderName(session.cwd);
}

/** The name shown for the session: the user's own name, else the conversation title or folder. */
export function sessionTitle(session: Session): string {
  const custom = session.customTitle?.trim() ?? '';
  return custom !== '' ? custom : automaticTitle(session);
}

/** The account the session is on right now; empty while auto rotation has not chosen one. */
export function currentAccount(session: Session): string {
  return session.status?.account || (isRotating(session) ? '' : session.account);
}

/** When the session was last active, epoch ms: its own record or the core's status write, whichever is newer. */
export function lastActiveAtOf(session: Session): number {
  const reported = session.status?.updated_at ?? 0;
  const fromStatus = reported > 0 ? Math.round(reported * 1000) : 0;
  return Math.max(session.lastActiveAt ?? 0, fromStatus);
}

/**
 * What the session list shows for recent activity: "活跃中" while the session is working (or
 * switching accounts), otherwise how long ago it was last active; null when nothing is known.
 */
export function recentActivityLabel(session: Session, now: number): string | null {
  const display = displayStateOf(session);
  if (isWorking(display) || display === 'switching') return '活跃中';
  const at = lastActiveAtOf(session);
  if (at <= 0) return null;
  return ageLabel(Math.max(0, now - at) / 1000);
}

/** The conversation this session belongs to, from the latest status or the resume request. */
export function conversationOf(session: Session): string {
  return session.status?.conversation_id || session.resumeConversationId || '';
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
