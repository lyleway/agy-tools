import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { created } from '../test/fakeTerminal';
import { installBridge, resetApp } from '../test/harness';
import { statusOn } from '../test/sessionStatus';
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

  it('puts each new session at the top of the list, keeping the others in order', async () => {
    installBridge();
    const first = await useSessions.getState().start(AUTO_OPTIONS);
    const second = await useSessions.getState().start(AUTO_OPTIONS);
    const third = await useSessions.getState().start(AUTO_OPTIONS);

    expect(sessions().map((session) => session.id)).toEqual([third, second, first]);
    expect(useSessions.getState().activeId).toBe(third);
  });

  it('keeps the newest-first order across a relaunch', async () => {
    installBridge();
    const first = await useSessions.getState().start(AUTO_OPTIONS);
    useSessions.getState().applyStatus(first, {
      ...statusOn('alice@gmail.com'),
      conversation_id: 'conv-first',
    });
    const second = await useSessions.getState().start(AUTO_OPTIONS);
    useSessions.getState().applyStatus(second, {
      ...statusOn('alice@gmail.com'),
      conversation_id: 'conv-second',
    });
    expect(loadSavedSessions().map((session) => session.id)).toEqual([second, first]);

    useSessions.setState(useSessions.getInitialState(), true);
    installBridge();
    await useSessions.getState().restoreSaved();

    expect(sessions().map((session) => session.id)).toEqual([second, first]);
    expect(useSessions.getState().activeId).toBe(second);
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

describe('delete', () => {
  it('deletes the conversation through the backend and removes the tab', async () => {
    const bridge = installBridge();
    const remove = vi.spyOn(bridge, 'deleteSession');
    const id = await useSessions.getState().start(AUTO_OPTIONS);
    useSessions.getState().applyStatus(id, {
      ...statusOn('alice@gmail.com'),
      conversation_id: 'conv-delete',
    });

    expect(await useSessions.getState().delete(id)).toBe(true);

    expect(remove).toHaveBeenCalledWith(id, 'conv-delete');
    expect(sessions()).toEqual([]);
    expect(loadSavedSessions()).toEqual([]);
  });

  it('removes a session that never started a conversation without deleting backend data', async () => {
    const bridge = installBridge();
    const remove = vi.spyOn(bridge, 'deleteSession');
    const id = await useSessions.getState().start(AUTO_OPTIONS);

    expect(await useSessions.getState().delete(id)).toBe(true);

    expect(remove).not.toHaveBeenCalled();
    expect(sessions()).toEqual([]);
  });
});

describe('custom session names', () => {
  it('keeps the name across status updates and relaunch, and clears back to the conversation title', async () => {
    installBridge();
    const id = await useSessions.getState().start(AUTO_OPTIONS);
    useSessions.getState().applyStatus(id, { ...statusOn('alice@gmail.com'), title: '重构认证' });

    useSessions.getState().rename(id, '  认证改造  ');
    expect(sessions()[0]).toMatchObject({ title: '认证改造', customTitle: '认证改造' });
    expect(loadSavedSessions()[0]).toMatchObject({ title: '重构认证', customTitle: '认证改造' });

    useSessions.getState().applyStatus(id, { ...statusOn('alice@gmail.com'), title: '重构认证（续）' });
    expect(sessions()[0]).toMatchObject({ title: '认证改造', customTitle: '认证改造' });

    useSessions.setState(useSessions.getInitialState(), true);
    installBridge();
    await useSessions.getState().restoreSaved();
    expect(sessions()[0]).toMatchObject({
      id,
      title: '认证改造',
      customTitle: '认证改造',
      status: { title: '重构认证（续）' },
    });

    useSessions.getState().rename(id, '   ');
    expect(sessions()[0]?.title).toBe('重构认证（续）');
    expect(sessions()[0]?.customTitle).toBeUndefined();
    expect(loadSavedSessions()[0]).toMatchObject({ title: '重构认证（续）' });
    expect(loadSavedSessions()[0]?.customTitle).toBeUndefined();
  });

  it('keeps any non-blank name as the custom name and ignores unknown sessions', async () => {
    installBridge();
    const id = await useSessions.getState().start(AUTO_OPTIONS);
    useSessions.getState().applyStatus(id, { ...statusOn('alice@gmail.com'), title: '重构认证' });

    useSessions.getState().rename(id, ' 重构认证 ');
    expect(sessions()[0]).toMatchObject({ title: '重构认证', customTitle: '重构认证' });

    useSessions.getState().rename(id, '临时');
    useSessions.getState().rename('missing', 'x');
    expect(sessions()).toHaveLength(1);
    expect(sessions()[0]).toMatchObject({ id, title: '临时', customTitle: '临时' });
  });

  it('starts a session under a carried custom name', async () => {
    installBridge();
    const id = await useSessions.getState().start({
      ...AUTO_OPTIONS,
      resume: 'c1',
      customTitle: ' 登录排查 ',
    });

    expect(sessions()[0]).toMatchObject({ id, title: '登录排查', customTitle: '登录排查' });
    useSessions.getState().applyStatus(id, { ...statusOn('alice@gmail.com'), title: '核心标题' });
    expect(sessions()[0]?.title).toBe('登录排查');
    expect(loadSavedSessions()[0]).toMatchObject({ title: '核心标题', customTitle: '登录排查' });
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
    expect(useSessions.getState().activeId).toBe(first);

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

  it('persists sessions with a conversation id and restores them on relaunch as ended', async () => {
    installBridge();
    const id = await useSessions.getState().start({ ...AUTO_OPTIONS, proxy: 'http://127.0.0.1:7890' });
    const blank = await useSessions.getState().start(PINNED_OPTIONS);
    useSessions.getState().applyStatus(id, { ...statusOn('alice@gmail.com'), title: '重构认证' });
    expect(blank).not.toBe(id);

    // Simulate app relaunch without clearing localStorage (a fresh backend has no live session).
    useSessions.setState(useSessions.getInitialState(), true);
    expect(sessions()).toEqual([]);
    installBridge();

    await useSessions.getState().restoreSaved();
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
    installBridge();
    await useSessions.getState().restoreSaved();
    expect(sessions()).toEqual([]);
  });

  it('restores live backend sessions after a window reload instead of showing them ended', async () => {
    const bridge = installBridge();
    const stop = connect(bridge);
    const id = await useSessions.getState().start(AUTO_OPTIONS);
    await vi.advanceTimersByTimeAsync(1000);
    const before = sessions()[0]?.status;
    expect(before?.state).toBe('running');
    const terminalsBefore = created.length;

    // A window reload drops the in-memory store but leaves the backend process and PTYs alive.
    useSessions.setState(useSessions.getInitialState(), true);
    await useSessions.getState().restoreSaved();

    expect(sessions()).toHaveLength(1);
    expect(sessions()[0]).toMatchObject({
      id,
      status: {
        state: 'running',
        account: before?.account,
        conversation_id: before?.conversation_id,
      },
    });
    expect(sessions()[0]?.exitCode).toBeUndefined();
    expect(created.length).toBe(terminalsBefore + 1);
    expect(created.at(-1)?.disposed).toBe(false);
    expect(bridge.controls.closed).toEqual([]);
    stop();
  });

  it('closes backend sessions a reloaded window has no saved tab for', async () => {
    const bridge = installBridge();
    const id = await useSessions.getState().start(AUTO_OPTIONS);
    expect(loadSavedSessions()).toEqual([]);

    useSessions.setState(useSessions.getInitialState(), true);
    await useSessions.getState().restoreSaved();

    expect(bridge.controls.closed).toEqual([id]);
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
    installBridge();
    await useSessions.getState().restoreSaved();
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
    await useSessions.getState().restoreSaved();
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
    await useSessions.getState().restoreSaved();
    await useSessions.getState().refreshModels(() => Promise.reject(new Error('unreadable')));

    expect(sessions()[0]?.model).toBe('claude-sonnet-5-5-medium');
  });
});

describe('recent activity', () => {
  it('records when a session starts, when the backend reports activity and when it exits', async () => {
    vi.setSystemTime(new Date('2027-01-04T10:00:00Z'));
    installBridge();
    const id = await useSessions.getState().start(AUTO_OPTIONS);
    const startedAt = Date.now();
    expect(sessions()[0]?.lastActiveAt).toBe(startedAt);

    await vi.advanceTimersByTimeAsync(5000);
    const reportedAt = Date.now();
    useSessions.getState().applyStatus(id, { ...statusOn('alice@gmail.com'), updated_at: reportedAt / 1000 });
    expect(sessions()[0]?.lastActiveAt).toBe(Math.round(reportedAt));
    expect(loadSavedSessions()[0]?.lastActiveAt).toBe(Math.round(reportedAt));

    await vi.advanceTimersByTimeAsync(5000);
    const exitedAt = Date.now();
    useSessions.getState().applyExit(id, 0);
    expect(sessions()[0]?.lastActiveAt).toBe(exitedAt);
    expect(loadSavedSessions()[0]?.lastActiveAt).toBe(exitedAt);
  });

  it('counts user input as activity, refreshed at most every ten seconds', async () => {
    vi.setSystemTime(new Date('2027-01-04T10:00:00Z'));
    installBridge();
    await useSessions.getState().start(AUTO_OPTIONS);
    await vi.advanceTimersByTimeAsync(5000);
    created[0]?.io.send('h');
    expect(sessions()[0]?.lastActiveAt).toBe(Date.now());
    const touchedAt = Date.now();

    await vi.advanceTimersByTimeAsync(2000);
    created[0]?.io.send('i');
    expect(sessions()[0]?.lastActiveAt).toBe(touchedAt);

    await vi.advanceTimersByTimeAsync(9000);
    created[0]?.io.send('\r');
    expect(sessions()[0]?.lastActiveAt).toBe(Date.now());
  });

  it('restores activity from saved tabs or agy conversations for older tabs', async () => {
    localStorage.setItem(
      'agy.sessions',
      JSON.stringify([
        {
          id: 's-saved',
          title: '有记录',
          cwd: '/Users/me/demo',
          account: 'auto:Pro',
          model: '',
          conversationId: 'conv-saved',
          lastAccount: 'alice@gmail.com',
          lastActiveAt: 1_800_000_000_000,
        },
        {
          id: 's-old',
          title: '旧会话',
          cwd: '/Users/me/demo',
          account: 'auto:Pro',
          model: '',
          conversationId: 'conv-old',
          lastAccount: 'alice@gmail.com',
        },
        {
          id: 's-unknown',
          title: '没有记录',
          cwd: '/Users/me/demo',
          account: 'auto:Pro',
          model: '',
          conversationId: 'conv-unknown',
          lastAccount: 'alice@gmail.com',
        },
      ]),
    );
    installBridge({
      conversations: [
        { conversation_id: 'conv-saved', title: '有记录', cwd: '/Users/me/demo', updated_at: 1_800_000_050 },
        { conversation_id: 'conv-old', title: '旧会话', cwd: '/Users/me/demo', updated_at: 1_700_000_000 },
      ],
    });
    await useSessions.getState().restoreSaved();

    expect(sessions().map((session) => [session.id, session.lastActiveAt])).toEqual([
      ['s-saved', 1_800_000_050_000],
      ['s-old', 1_700_000_000_000],
      ['s-unknown', undefined],
    ]);
    expect(loadSavedSessions().map((session) => [session.id, session.lastActiveAt])).toEqual([
      ['s-saved', 1_800_000_050_000],
      ['s-old', 1_700_000_000_000],
      ['s-unknown', undefined],
    ]);
  });
});

describe('connection problems', () => {
  it('wires terminal OSC 52 clipboard copies and queries to the bridge clipboard', async () => {
    const bridge = installBridge({ clipboard: { kind: 'text', text: 'clip text' } });
    const write = vi.spyOn(bridge, 'clipboardWrite').mockResolvedValue(undefined);
    await useSessions.getState().start(AUTO_OPTIONS);
    const io = created.at(-1)?.io;

    io?.writeClipboard?.('copied');
    expect(write).toHaveBeenCalledWith('copied');
    await expect(io?.readClipboard?.()).resolves.toBe('clip text');

    vi.spyOn(bridge, 'clipboardRead').mockResolvedValueOnce({ kind: 'media' });
    await expect(io?.readClipboard?.()).resolves.toBe('');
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
