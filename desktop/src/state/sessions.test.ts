import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { SessionActivity } from '../domain/types';
import { created } from '../test/fakeTerminal';
import { installBridge, resetApp } from '../test/harness';
import { loadSavedSessions } from './prefs';
import { useSessions } from './sessions';
import type { StartOptions } from './sessions';
import { useUi } from './ui';
import { connect } from './wiring';

vi.mock('../terminal/managed', () => import('../test/fakeTerminal'));

const AUTO_OPTIONS: StartOptions = { account: 'auto:Pro', model: '', cwd: '/Users/me/projects/demo' };
const PINNED_OPTIONS: StartOptions = { ...AUTO_OPTIONS, account: 'bob.work@gmail.com' };

const sessions = () => useSessions.getState().sessions;
const toasts = () => useUi.getState().toasts.map((toast) => toast.message);

beforeEach(() => {
  vi.useFakeTimers();
  resetApp();
});

afterEach(() => {
  vi.useRealTimers();
});

describe('start', () => {
  it('adds the session, makes it the visible one and feeds its output to the terminal', async () => {
    const bridge = installBridge();
    const stop = connect(bridge);

    const id = await useSessions.getState().start(AUTO_OPTIONS);

    expect(sessions()).toMatchObject([{ id, title: 'demo', account: 'auto:Pro', status: null }]);
    expect(useSessions.getState().activeId).toBe(id);

    await vi.advanceTimersByTimeAsync(1000);
    expect(created).toHaveLength(1);
    expect(created[0]?.text).toContain('Antigravity');
    expect(sessions()[0]?.status).toMatchObject({ state: 'running', mode: 'auto' });
    stop();
  });

  it('applies status that arrives before the session is known', async () => {
    const bridge = installBridge({ delay: 50 });
    const stop = connect(bridge);

    const starting = useSessions.getState().start(AUTO_OPTIONS);
    await vi.advanceTimersByTimeAsync(60);
    await starting;

    expect(sessions()[0]?.status?.state).toBe('starting');
    stop();
  });

  it('leaves nothing behind when the backend refuses', async () => {
    installBridge();

    await expect(useSessions.getState().start({ ...AUTO_OPTIONS, cwd: '/missing' })).rejects.toThrow(
      '找不到工作目录',
    );

    expect(sessions()).toEqual([]);
    expect(created[0]?.disposed).toBe(true);
  });

  it('sends what is typed to the session and its size changes along', async () => {
    const bridge = installBridge();
    const resize = vi.spyOn(bridge, 'resizeSession');
    const id = await useSessions.getState().start(AUTO_OPTIONS);

    created[0]?.io.send('hello');
    created[0]?.io.resize(100, 30);

    expect(bridge.controls.typed.get(id)).toEqual(['hello']);
    expect(resize).toHaveBeenCalledWith(id, 100, 30);
  });
});

describe('links in the terminal', () => {
  it('open in the browser, and say so when that is not possible', async () => {
    const bridge = installBridge();
    const open = vi.spyOn(bridge, 'openUrl');
    await useSessions.getState().start(AUTO_OPTIONS);

    created[0]?.io.openLink('https://example.com/docs');
    await vi.advanceTimersByTimeAsync(0);
    expect(open).toHaveBeenCalledWith('https://example.com/docs');
    expect(toasts()).toEqual([]);

    open.mockRejectedValueOnce(new Error('not allowed'));
    created[0]?.io.openLink('https://example.com/other');
    await vi.advanceTimersByTimeAsync(0);
    expect(toasts()).toEqual(['没能打开链接']);
  });
});

describe('close', () => {
  it('ends a running session, discards its terminal and ignores whatever it says afterwards', async () => {
    const bridge = installBridge();
    const stop = connect(bridge);
    const id = await useSessions.getState().start(AUTO_OPTIONS);

    useSessions.getState().close(id);
    await vi.advanceTimersByTimeAsync(1000);

    expect(bridge.controls.closed).toEqual([id]);
    expect(created[0]?.disposed).toBe(true);
    expect(sessions()).toEqual([]);
    expect(useSessions.getState().activeId).toBeNull();
    stop();
  });

  it('does not ask a finished session to end again', async () => {
    const bridge = installBridge();
    const stop = connect(bridge);
    const id = await useSessions.getState().start(AUTO_OPTIONS);
    bridge.writeSession(id, '/exit\r');
    await vi.advanceTimersByTimeAsync(10);
    expect(sessions()[0]?.exitCode).toBe(0);

    useSessions.getState().close(id);

    expect(bridge.controls.closed).toEqual([]);
    expect(sessions()).toEqual([]);
    stop();
  });

  it('moves to the neighbouring session when the visible one goes', async () => {
    installBridge();
    const first = await useSessions.getState().start(AUTO_OPTIONS);
    const second = await useSessions.getState().start(AUTO_OPTIONS);
    const third = await useSessions.getState().start(AUTO_OPTIONS);
    useSessions.getState().activate(second);

    useSessions.getState().close(second);
    expect(useSessions.getState().activeId).toBe(third);

    useSessions.getState().close(third);
    expect(useSessions.getState().activeId).toBe(first);
  });

  it('keeps the visible session when another one goes', async () => {
    installBridge();
    const first = await useSessions.getState().start(AUTO_OPTIONS);
    const second = await useSessions.getState().start(AUTO_OPTIONS);

    useSessions.getState().close(first);

    expect(useSessions.getState().activeId).toBe(second);
  });
});

describe('activate and cycle', () => {
  it('only activates sessions that exist', async () => {
    installBridge();
    const id = await useSessions.getState().start(AUTO_OPTIONS);

    useSessions.getState().activate('nope');

    expect(useSessions.getState().activeId).toBe(id);
  });

  it('wraps around in both directions', async () => {
    installBridge();
    const first = await useSessions.getState().start(AUTO_OPTIONS);
    const second = await useSessions.getState().start(AUTO_OPTIONS);

    useSessions.getState().cycle(1);
    expect(useSessions.getState().activeId).toBe(first);
    useSessions.getState().cycle(-1);
    expect(useSessions.getState().activeId).toBe(second);
  });

  it('stays put with a single session', async () => {
    installBridge();
    const id = await useSessions.getState().start(AUTO_OPTIONS);

    useSessions.getState().cycle(1);

    expect(useSessions.getState().activeId).toBe(id);
  });
});

describe('account changes of an auto-rotating session', () => {
  const statusOn = (account: string) => ({
    mode: 'auto' as const,
    model: '',
    account,
    state: 'running' as const,
    conversation_id: 'c1',
    message: '',
    updated_at: 0,
  });

  it('tells the user when the session moves to another account', async () => {
    installBridge();
    const id = await useSessions.getState().start(AUTO_OPTIONS);

    useSessions.getState().applyStatus(id, statusOn('alice@gmail.com'));
    expect(toasts()).toEqual([]);

    useSessions.getState().applyStatus(id, statusOn('bob.work@gmail.com'));
    expect(toasts()).toEqual(['「demo」已自动换到 bob.work']);
  });

  it('stays quiet when the account is unchanged', async () => {
    installBridge();
    const id = await useSessions.getState().start(AUTO_OPTIONS);

    useSessions.getState().applyStatus(id, statusOn('alice@gmail.com'));
    useSessions.getState().applyStatus(id, statusOn('alice@gmail.com'));

    expect(toasts()).toEqual([]);
  });

  it('stays quiet for a pinned session', async () => {
    installBridge();
    const id = await useSessions.getState().start(PINNED_OPTIONS);

    useSessions.getState().applyStatus(id, { ...statusOn('bob.work@gmail.com'), mode: 'pinned' });
    useSessions.getState().applyStatus(id, { ...statusOn('alice@gmail.com'), mode: 'pinned' });

    expect(toasts()).toEqual([]);
  });

  it('updates the session title from status and uses it in rotation toasts', async () => {
    installBridge();
    const id = await useSessions.getState().start(AUTO_OPTIONS);

    useSessions.getState().applyStatus(id, { ...statusOn('alice@gmail.com'), title: '排查登录问题' });
    expect(sessions()[0]?.title).toBe('排查登录问题');

    useSessions.getState().applyStatus(id, { ...statusOn('bob.work@gmail.com'), title: '排查登录问题' });
    expect(toasts()).toEqual(['「排查登录问题」已自动换到 bob.work']);

    useSessions.getState().applyStatus(id, { ...statusOn('bob.work@gmail.com'), title: '' });
    expect(sessions()[0]?.title).toBe('demo');
  });

  it('marks a background session unread when it finishes a turn or exits, and clears on focus', async () => {
    installBridge();
    const first = await useSessions.getState().start(AUTO_OPTIONS);
    const second = await useSessions.getState().start(AUTO_OPTIONS);
    expect(useSessions.getState().activeId).toBe(second);

    useSessions.getState().applyStatus(first, { ...statusOn('alice@gmail.com'), activity: 'working' });
    expect(sessions()[0]?.unread).toBeFalsy();

    useSessions.getState().applyStatus(first, { ...statusOn('alice@gmail.com'), activity: 'idle' });
    expect(sessions()[0]?.unread).toBe(true);

    // Resuming execution in background (e.g. after a sub-command) clears the stale unread dot.
    useSessions.getState().applyStatus(first, { ...statusOn('alice@gmail.com'), activity: 'working' });
    expect(sessions()[0]?.unread).toBe(false);

    // Truly finishing again restores the unread dot until the user focuses it.
    useSessions.getState().applyStatus(first, { ...statusOn('alice@gmail.com'), activity: 'idle' });
    expect(sessions()[0]?.unread).toBe(true);

    useSessions.getState().activate(first);
    expect(sessions()[0]?.unread).toBe(false);

    useSessions.getState().activate(second);
    useSessions.getState().applyExit(first, 0);
    expect(sessions()[0]?.unread).toBe(true);
  });

  it('marks a background session unread as soon as it waits for the user or fails', async () => {
    installBridge();
    const first = await useSessions.getState().start(AUTO_OPTIONS);
    await useSessions.getState().start(AUTO_OPTIONS);
    const report = (activity: SessionActivity) => {
      useSessions.getState().applyStatus(first, { ...statusOn('alice@gmail.com'), activity });
    };

    for (const waiting of ['confirm', 'input', 'review', 'error'] as const) {
      report('working');
      expect(sessions()[0]?.unread).toBe(false);
      report(waiting);
      expect(sessions()[0]?.unread, waiting).toBe(true);
      useSessions.getState().activate(first);
      useSessions.getState().activate(sessions()[1]?.id ?? '');
      expect(sessions()[0]?.unread).toBe(false);
    }
  });

  it('keeps a session that stopped working to wait for the user marked, until it works again', async () => {
    installBridge();
    const first = await useSessions.getState().start(AUTO_OPTIONS);
    await useSessions.getState().start(AUTO_OPTIONS);
    const report = (activity: SessionActivity) => {
      useSessions.getState().applyStatus(first, { ...statusOn('alice@gmail.com'), activity });
    };

    report('subagent');
    report('confirm');
    expect(sessions()[0]?.unread).toBe(true);
    report('input'); // another thing to answer: still marked, whatever the user did in between
    expect(sessions()[0]?.unread).toBe(true);
    report('working');
    expect(sessions()[0]?.unread).toBe(false);
    report('idle'); // the turn is over: that is news too
    expect(sessions()[0]?.unread).toBe(true);
  });

  it('does not mark the session in front, which the user sees anyway', async () => {
    installBridge();
    const id = await useSessions.getState().start(AUTO_OPTIONS);
    useSessions.getState().applyStatus(id, { ...statusOn('alice@gmail.com'), activity: 'confirm' });
    expect(sessions()[0]?.unread).toBeFalsy();
  });

  it('does not take a session that is only starting, or idle again from an error, for news', async () => {
    installBridge();
    const first = await useSessions.getState().start(AUTO_OPTIONS);
    await useSessions.getState().start(AUTO_OPTIONS);
    const report = (activity: SessionActivity) => {
      useSessions.getState().applyStatus(first, { ...statusOn('alice@gmail.com'), activity });
    };

    report('starting');
    report('idle');
    expect(sessions()[0]?.unread).toBeFalsy();
    report('error');
    useSessions.getState().activate(first);
    useSessions.getState().activate(sessions()[1]?.id ?? '');
    report('idle');
    expect(sessions()[0]?.unread).toBe(false);
  });

  it('persists sessions with a conversation id and restores them on relaunch as ended', async () => {
    installBridge();
    const id = await useSessions.getState().start({ ...AUTO_OPTIONS, proxy: 'http://127.0.0.1:7890' });
    const blank = await useSessions.getState().start(PINNED_OPTIONS);
    useSessions.getState().applyStatus(id, { ...statusOn('alice@gmail.com'), title: '重构认证' });
    expect(blank).not.toBe(id);

    // Simulate app relaunch without clearing localStorage.
    useSessions.setState(useSessions.getInitialState(), true);
    expect(sessions()).toEqual([]);

    useSessions.getState().restoreSaved();
    expect(sessions()).toHaveLength(1);
    expect(sessions()[0]).toMatchObject({
      id,
      title: '重构认证',
      proxy: 'http://127.0.0.1:7890',
      exitCode: null,
      status: { conversation_id: 'c1', account: 'alice@gmail.com' },
    });
    expect(useSessions.getState().activeId).toBe(id);

    useSessions.getState().close(id);
    useSessions.setState(useSessions.getInitialState(), true);
    useSessions.getState().restoreSaved();
    expect(sessions()).toEqual([]);
  });

  it('tracks the model the backend reports and keeps it across a relaunch', async () => {
    installBridge();
    const id = await useSessions.getState().start(AUTO_OPTIONS);
    useSessions.getState().applyStatus(id, {
      mode: 'auto',
      model: 'claude-sonnet-5-5-high',
      account: 'alice@gmail.com',
      state: 'running',
      conversation_id: 'conv-model',
      message: '',
      updated_at: 1,
    });

    expect(sessions()[0]?.model).toBe('claude-sonnet-5-5-high');
    expect(loadSavedSessions()[0]?.model).toBe('claude-sonnet-5-5-high');

    useSessions.setState(useSessions.getInitialState(), true);
    useSessions.getState().restoreSaved();
    expect(sessions()[0]?.model).toBe('claude-sonnet-5-5-high');
    expect(sessions()[0]?.status?.model).toBe('claude-sonnet-5-5-high');
  });

  it('keeps the known model when a status report leaves it empty', async () => {
    installBridge();
    const id = await useSessions.getState().start({
      ...AUTO_OPTIONS,
      model: 'claude-sonnet-5-5-high',
    });
    useSessions.getState().applyStatus(id, {
      mode: 'auto',
      model: '',
      account: 'alice@gmail.com',
      state: 'running',
      conversation_id: 'conv-model',
      message: '',
      updated_at: 1,
    });
    expect(sessions()[0]?.model).toBe('claude-sonnet-5-5-high');
  });

  it('corrects restored sessions with the model their conversation last ran on', async () => {
    const bridge = installBridge({
      conversationModels: { 'conv-old': 'claude-sonnet-5-5-high' },
    });
    localStorage.setItem(
      'agy.sessions',
      JSON.stringify([
        {
          id: 's-old',
          title: '旧会话',
          cwd: '/Users/me/demo',
          account: 'auto:Pro',
          model: '',
          conversationId: 'conv-old',
          lastAccount: 'alice@gmail.com',
        },
      ]),
    );
    useSessions.getState().restoreSaved();
    await useSessions.getState().refreshModels((id) => bridge.conversationModel(id));

    expect(sessions()[0]?.model).toBe('claude-sonnet-5-5-high');
    expect(sessions()[0]?.status?.model).toBe('claude-sonnet-5-5-high');
    expect(loadSavedSessions()[0]?.model).toBe('claude-sonnet-5-5-high');
  });

  it('keeps the saved model when the conversation model cannot be read', async () => {
    installBridge();
    localStorage.setItem(
      'agy.sessions',
      JSON.stringify([
        {
          id: 's-old',
          title: '旧会话',
          cwd: '/Users/me/demo',
          account: 'auto:Pro',
          model: 'claude-sonnet-5-5-medium',
          conversationId: 'conv-old',
          lastAccount: 'alice@gmail.com',
        },
      ]),
    );
    useSessions.getState().restoreSaved();
    await useSessions.getState().refreshModels(() => Promise.reject(new Error('unreadable')));

    expect(sessions()[0]?.model).toBe('claude-sonnet-5-5-medium');
  });

  it('never misreads PTY text as connectionProblem and tracks backend status + dismissal', async () => {
    const bridge = installBridge();
    let emitBytes: ((bytes: Uint8Array) => void) | undefined;
    vi.spyOn(bridge, 'createSession').mockImplementation((_req, onOutput) => {
      emitBytes = onOutput;
      return Promise.resolve('s-live');
    });

    const id = await useSessions.getState().start(AUTO_OPTIONS);
    const enc = new TextEncoder();

    // Even after submitting prompts and going busy, arbitrary PTY output (user paste, code, tests)
    // must never trigger a false-positive connectionProblem banner.
    useSessions.getState().applyStatus(id, { ...statusOn('alice@gmail.com'), activity: 'working' });
    emitBytes?.(enc.encode('UNAUTHENTICATED (code 401): pasted log\nEligibility check failed: EOF\n'));
    expect(sessions()[0]?.status?.connection_problem).toBeUndefined();

    // Backend-reported connection_problem surfaces and can be dismissed per incident timestamp.
    useSessions.getState().applyStatus(id, {
      ...statusOn('alice@gmail.com'),
      connection_problem: 'auth',
      connection_problem_at: 1000,
    });
    expect(sessions()[0]?.status?.connection_problem).toBe('auth');
    useSessions.getState().dismissConnectionProblem(id);
    expect(sessions()[0]?.dismissedProblemAt).toBe(1000);

    // When backend clears connection_problem on recovery, dismissedProblemAt resets cleanly.
    useSessions.getState().applyStatus(id, statusOn('alice@gmail.com'));
    expect(sessions()[0]?.dismissedProblemAt).toBeUndefined();
  });
});
