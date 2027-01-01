import { describe, expect, it } from 'vitest';
import {
  SESSION_NAME_MAX,
  automaticTitle,
  connectionProblemOf,
  conversationOf,
  currentAccount,
  displayStateOf,
  isMidTurn,
  isRotating,
  isWorking,
  modeLabel,
  needsUser,
  normalizeSessionName,
  phaseOf,
  recentActivityLabel,
  reportsQuotaLimit,
  sessionTitle,
  statePresentation,
  lastActiveAtOf,
} from './session';
import type { DisplayState } from './session';
import type { Session, SessionActivity, SessionStatus } from './types';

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

describe('recent activity', () => {
  it('takes the newer of the stored activity time and the status write', () => {
    expect(lastActiveAtOf(session({ lastActiveAt: 1_700_000_000_000 }))).toBe(1_700_000_000_000);
    expect(
      lastActiveAtOf(
        session({
          lastActiveAt: 1_700_000_000_000,
          status: status('running', '', { updated_at: 1_700_000_100 }),
        }),
      ),
    ).toBe(1_700_000_100_000);
    expect(
      lastActiveAtOf(
        session({
          lastActiveAt: 1_700_000_200_000,
          status: status('running', '', { updated_at: 1_700_000_100 }),
        }),
      ),
    ).toBe(1_700_000_200_000);
    expect(lastActiveAtOf(session({ status: status('running') }))).toBe(0);
  });

  it('says the session is active while it works, otherwise how long ago it was active', () => {
    const now = 1_800_000_000_000;
    const working = session({
      status: status('running', '', { activity: 'working', updated_at: now / 1000 }),
    });
    expect(recentActivityLabel(working, now)).toBe('活跃中');
    const switching = session({
      status: status('switching', '', { updated_at: now / 1000 }),
    });
    expect(recentActivityLabel(switching, now)).toBe('活跃中');
    expect(recentActivityLabel(session({ lastActiveAt: now - 5 * 60_000 - 1 }), now)).toBe(
      '5 分钟前',
    );
    expect(recentActivityLabel(session({ lastActiveAt: now - 2 * 3_600_000 - 1 }), now)).toBe(
      '2 小时前',
    );
    expect(recentActivityLabel(session({ lastActiveAt: now + 60_000 }), now)).toBe('刚刚');
    expect(recentActivityLabel(session(), now)).toBeNull();
  });
});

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
  const running = (activity: SessionActivity, extra: Partial<SessionStatus> = {}): Session =>
    session({ status: status('running', '', { activity, ...extra }) });

  it('shows a session before its first report as starting, and not as anything to look at', () => {
    expect(displayStateOf(session())).toBe('starting');
    expect(statePresentation(session())).toEqual({ label: '启动中', tone: 'muted', mark: 'none' });
  });

  it('shows the agent working with moving bars, and a session handing over the same', () => {
    const working = { label: '运行中', tone: 'good', mark: 'waves' };
    expect(displayStateOf(running('working'))).toBe('working');
    expect(statePresentation(running('working'))).toEqual(working);
    expect(statePresentation(session({ status: status('switching') }))).toEqual(working);
  });

  it('counts the subagents when only they run', () => {
    expect(displayStateOf(running('subagent'))).toBe('subagent');
    expect(statePresentation(running('subagent', { subagents: 2 }))).toEqual({
      label: '子代理 ×2 运行中',
      tone: 'good',
      mark: 'waves',
    });
    expect(statePresentation(running('subagent')).label).toBe('子代理运行中');
  });

  it('points at a session that waits for the user, or went wrong, with a dot', () => {
    const waiting = { tone: 'attention', mark: 'dot' };
    expect(statePresentation(running('confirm'))).toEqual({ label: '待确认', ...waiting });
    expect(statePresentation(running('input'))).toEqual({ label: '待输入', ...waiting });
    expect(statePresentation(running('review'))).toEqual({ label: '待评审', ...waiting });
    expect(statePresentation(running('error'))).toEqual({ label: '出错', tone: 'danger', mark: 'dot' });
  });

  it('calls an idle session idle, not stopped', () => {
    expect(displayStateOf(running('idle'))).toBe('idle');
    expect(statePresentation(running('idle'))).toEqual({ label: '空闲', tone: 'muted', mark: 'none' });
    expect(displayStateOf(session({ status: status('running') }))).toBe('idle');
  });

  it('shows what stopped as stopped, whatever it last did', () => {
    const stopped = { label: '已停止', tone: 'muted', mark: 'none' };
    expect(statePresentation(session({ status: status('exhausted') }))).toEqual(stopped);
    expect(statePresentation(session({ status: status('failed') }))).toEqual(stopped);
    const ended = session({ status: status('running', '', { activity: 'confirm' }), exitCode: 0 });
    expect(displayStateOf(ended)).toBe('ended');
    expect(statePresentation(ended)).toEqual(stopped);
  });
});

describe('what a display state means for the user', () => {
  const all: DisplayState[] = [
    'starting', 'idle', 'working', 'subagent', 'confirm', 'input', 'review', 'error',
    'switching', 'exhausted', 'failed', 'ended',
  ];
  const among = (test: (display: DisplayState) => boolean) => all.filter(test);

  it('works while the agent or a subagent runs', () => {
    expect(among(isWorking)).toEqual(['working', 'subagent']);
  });

  it('is mid-turn from the first token to the last, waiting for the user included', () => {
    expect(among(isMidTurn)).toEqual(['working', 'subagent', 'confirm', 'input', 'review']);
  });

  it('needs the user when something waits for an answer or went wrong', () => {
    expect(among(needsUser)).toEqual(['confirm', 'input', 'review', 'error']);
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

  it('prefers the custom name, keeping the automatic title for when it is cleared', () => {
    const named = session({
      title: '登录排查',
      customTitle: '登录排查',
      status: status('running', '', { title: '优化会话列表' }),
    });
    expect(sessionTitle(named)).toBe('登录排查');
    expect(automaticTitle(named)).toBe('优化会话列表');
    expect(automaticTitle(session({ customTitle: '登录排查' }))).toBe('blog');
    expect(sessionTitle(session({ customTitle: '   ', status: status('running', '', { title: '优化会话列表' }) }))).toBe(
      '优化会话列表',
    );
  });

  it('trims and caps a custom name, reading blank as none', () => {
    expect(normalizeSessionName('  登录排查  ')).toBe('登录排查');
    expect(normalizeSessionName('   ')).toBe('');
    expect(normalizeSessionName('a'.repeat(SESSION_NAME_MAX + 10))).toHaveLength(SESSION_NAME_MAX);
    const emoji = '😀'.repeat(SESSION_NAME_MAX + 5);
    expect(normalizeSessionName(emoji)).toBe('😀'.repeat(SESSION_NAME_MAX));
  });
});

describe('conversationOf', () => {
  it('prefers the conversation reported by status', () => {
    expect(
      conversationOf(
        session({
          status: status('running', '', { conversation_id: 'conv-reported' }),
          resumeConversationId: 'conv-resume',
        }),
      ),
    ).toBe('conv-reported');
  });

  it('falls back to the conversation asked for while reopening before any status arrives', () => {
    expect(conversationOf(session({ resumeConversationId: 'conv-resume' }))).toBe('conv-resume');
    expect(conversationOf(session({ status: status('running'), resumeConversationId: 'conv-resume' }))).toBe(
      'conv-resume',
    );
    expect(conversationOf(session())).toBe('');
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
    expect(reportsQuotaLimit({ ...stuck, activity: 'working', updated_at: 9 }, stuck)).toBe(false);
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
