import { describe, expect, it } from 'vitest';
import {
  connectionProblemOf,
  currentAccount,
  displayStateOf,
  isRotating,
  modeLabel,
  phaseOf,
  reportsQuotaLimit,
  sessionTitle,
  statePresentation,
} from './session';
import type { Session, SessionStatus } from './types';

function session(overrides: Partial<Session> = {}): Session {
  return { id: 's1', title: 'blog', cwd: '/w/blog', account: 'auto:Pro', model: '', status: null, ...overrides };
}

function status(
  state: SessionStatus['state'],
  account = '',
  extra: Partial<SessionStatus> = {},
): SessionStatus {
  return { mode: 'auto', model: '', account, state, conversation_id: '', message: '', updated_at: 0, ...extra };
}

describe('phaseOf', () => {
  it('follows the reported state, starting before any report', () => {
    expect(phaseOf(session())).toBe('starting');
    expect(phaseOf(session({ status: status('running') }))).toBe('running');
    expect(phaseOf(session({ status: status('exhausted') }))).toBe('exhausted');
  });

  it('is ended once the process has exited, unless it failed to start', () => {
    expect(phaseOf(session({ status: status('running'), exitCode: 0 }))).toBe('ended');
    expect(phaseOf(session({ exitCode: null }))).toBe('ended');
    expect(phaseOf(session({ status: status('failed'), exitCode: 2 }))).toBe('failed');
  });
});

describe('displayStateOf and statePresentation', () => {
  it('tracks internal busy/idle states while presenting only running and stopped', () => {
    expect(displayStateOf(session())).toBe('starting');
    expect(statePresentation(session())).toMatchObject({
      state: 'stopped',
      label: '已停止',
      tone: 'muted',
      running: false,
    });

    const busy = session({ status: status('running', '', { activity: 'busy' }) });
    expect(displayStateOf(busy)).toBe('busy');
    expect(statePresentation(busy)).toMatchObject({
      state: 'running',
      label: '运行中',
      tone: 'good',
      running: true,
    });

    const idle = session({ status: status('running', '', { activity: 'idle' }) });
    expect(displayStateOf(idle)).toBe('idle');
    expect(statePresentation(idle)).toMatchObject({
      state: 'stopped',
      label: '已停止',
      tone: 'muted',
      running: false,
    });

    expect(statePresentation(session({ status: status('switching') })).running).toBe(true);
    expect(statePresentation(session({ status: status('exhausted') })).running).toBe(false);
    expect(statePresentation(session({ status: status('failed') }))).toMatchObject({
      state: 'stopped',
      label: '已停止',
      tone: 'muted',
      running: false,
    });
    expect(statePresentation(session({ status: status('running'), exitCode: 0 }))).toMatchObject({
      state: 'stopped',
      label: '已停止',
      tone: 'muted',
      running: false,
    });
  });
});

describe('sessionTitle', () => {
  it('uses the conversation title when known and falls back to the folder name', () => {
    expect(sessionTitle(session())).toBe('blog');
    expect(sessionTitle(session({ status: status('running', '', { title: '   ' }) }))).toBe('blog');
    expect(sessionTitle(session({ status: status('running', '', { title: '优化会话列表' }) }))).toBe(
      '优化会话列表',
    );
  });
});

describe('currentAccount', () => {
  it('prefers what the session reports', () => {
    expect(currentAccount(session({ status: status('running', 'b@x.com') }))).toBe('b@x.com');
  });

  it('falls back to the pinned account, and is empty for rotation that has not chosen', () => {
    expect(currentAccount(session({ account: 'a@x.com' }))).toBe('a@x.com');
    expect(currentAccount(session())).toBe('');
  });
});

describe('isRotating and modeLabel', () => {
  it('name the two ways of running, and the group an automatic session moves in', () => {
    expect(isRotating(session())).toBe(true);
    expect(modeLabel(session())).toBe('自动轮换 · Pro');
    expect(isRotating(session({ account: 'a@x.com' }))).toBe(false);
    expect(modeLabel(session({ account: 'a@x.com' }))).toBe('固定账号');
  });

  it('read a session saved before groups existed as pinned, not as a rotating one', () => {
    expect(isRotating(session({ account: 'auto' }))).toBe(false);
  });
});

describe('reportsQuotaLimit', () => {
  const running = status('running', 'a@x.com');
  const stuck = status('exhausted', 'a@x.com', { message: 'Claude / GPT 额度已用尽' });

  it('is news when a session runs into a limit or starts to move on from it', () => {
    expect(reportsQuotaLimit(stuck, running)).toBe(true);
    expect(reportsQuotaLimit(status('switching', 'a@x.com'), running)).toBe(true);
    expect(reportsQuotaLimit(stuck, null)).toBe(true);
  });

  it('is news again when a session already at a limit reports another', () => {
    expect(reportsQuotaLimit({ ...stuck, message: 'Gemini 额度已用尽' }, stuck)).toBe(true);
    expect(reportsQuotaLimit(status('switching', 'a@x.com'), stuck)).toBe(true);
  });

  it('is no news when the report repeats the last one, or tells of nothing running out', () => {
    expect(reportsQuotaLimit({ ...stuck, activity: 'busy', updated_at: 9 }, stuck)).toBe(false);
    for (const state of ['starting', 'running', 'failed'] as const) {
      expect(reportsQuotaLimit(status(state, 'a@x.com'), stuck)).toBe(false);
      expect(reportsQuotaLimit(status(state), null)).toBe(false);
    }
  });
});

describe('connectionProblemOf', () => {
  it('returns active backend connection_problem until that specific incident is dismissed', () => {
    expect(connectionProblemOf(session())).toBeNull();

    const active = session({
      status: { ...status('running'), connection_problem: 'auth', connection_problem_at: 100 },
    });
    expect(connectionProblemOf(active)).toBe('auth');

    expect(connectionProblemOf({ ...active, dismissedProblemAt: 100 })).toBeNull();

    // A newer incident timestamp surfaces again even if an older one was dismissed.
    const newer = {
      ...active,
      dismissedProblemAt: 100,
      status: { ...status('running'), connection_problem: 'network' as const, connection_problem_at: 200 },
    };
    expect(connectionProblemOf(newer)).toBe('network');
  });
});
