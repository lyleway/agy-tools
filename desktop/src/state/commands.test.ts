import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { Session } from '../domain/types';
import { loadLaunch } from './prefs';
import { installBridge, resetApp } from '../test/harness';
import {
  handleMenu,
  requestCloseSession,
  requestQuit,
  resumeSession,
  startSession,
} from './commands';
import { useAccounts } from './accounts';
import { useSessions } from './sessions';
import { useTerminal } from './terminal';
import { useUi } from './ui';
import { connect } from './wiring';

vi.mock('../terminal/managed', () => import('../test/fakeTerminal'));

const OPTIONS = { account: 'auto:Pro', model: 'claude-sonnet-4-6', cwd: '/Users/me/demo' };
const dialogs = () => useUi.getState().dialogs;
const sessions = () => useSessions.getState().sessions;

beforeEach(() => {
  vi.useFakeTimers();
  resetApp();
});

afterEach(() => {
  vi.useRealTimers();
});

describe('startSession', () => {
  it('remembers the choice for the next new session', async () => {
    installBridge();

    await startSession({ ...OPTIONS, account: 'bob.work@gmail.com' });

    expect(loadLaunch()).toMatchObject({
      cwd: '/Users/me/demo',
      account: 'bob.work@gmail.com',
      model: 'claude-sonnet-4-6',
    });
    expect(sessions()).toHaveLength(1);
  });

  it('tells the user and passes the failure on, remembering nothing', async () => {
    installBridge();

    await expect(startSession({ ...OPTIONS, cwd: '/missing' })).rejects.toThrow('找不到工作目录');

    expect(useUi.getState().toasts.map((toast) => toast.message)).toEqual(['找不到工作目录']);
    expect(loadLaunch().cwd).toBe('');
  });
});

describe('requestCloseSession', () => {
  it('asks before ending a session that is still running', async () => {
    installBridge();
    const id = await useSessions.getState().start(OPTIONS);

    requestCloseSession(id);

    expect(dialogs()).toEqual([{ kind: 'close-session', id }]);
    expect(sessions()).toHaveLength(1);
  });

  it('removes a finished session without asking', async () => {
    const bridge = installBridge();
    const stop = connect(bridge);
    const id = await useSessions.getState().start(OPTIONS);
    bridge.writeSession(id, '/exit\r');

    requestCloseSession(id);

    expect(dialogs()).toEqual([]);
    expect(sessions()).toEqual([]);
    stop();
  });

  it('ignores a session that is already gone', () => {
    installBridge();

    requestCloseSession('gone');

    expect(dialogs()).toEqual([]);
  });
});

describe('requestQuit', () => {
  it('quits straight away when nothing is running', () => {
    const bridge = installBridge();
    const quit = vi.spyOn(bridge, 'quit');

    requestQuit();

    expect(quit).toHaveBeenCalledTimes(1);
    expect(dialogs()).toEqual([]);
  });

  it('asks first when sessions are running, and only once', async () => {
    const bridge = installBridge();
    const quit = vi.spyOn(bridge, 'quit');
    await useSessions.getState().start(OPTIONS);

    requestQuit();
    requestQuit();

    expect(dialogs()).toEqual([{ kind: 'quit' }]);
    expect(quit).not.toHaveBeenCalled();
  });
});

describe('resumeSession', () => {
  it('reopens the conversation on another account and retires the old session', async () => {
    const bridge = installBridge();
    const stop = connect(bridge);
    const create = vi.spyOn(bridge, 'createSession');
    const id = await useSessions.getState().start({ ...OPTIONS, proxy: 'socks5://127.0.0.1:1080' });
    await vi.advanceTimersByTimeAsync(1000);
    const session = sessions()[0] as Session;
    const conversation = session.status?.conversation_id ?? '';
    expect(conversation).not.toBe('');

    await resumeSession(session, 'carol@gmail.com');

    expect(create).toHaveBeenLastCalledWith(
      expect.objectContaining({
        account: 'carol@gmail.com',
        cwd: '/Users/me/demo',
        resume: conversation,
        proxy: 'socks5://127.0.0.1:1080',
      }),
      expect.any(Function),
    );
    expect(sessions().map((item) => item.account)).toEqual(['carol@gmail.com']);
    expect(sessions().map((item) => item.proxy)).toEqual(['socks5://127.0.0.1:1080']);
    expect(sessions().some((item) => item.id === id)).toBe(false);
    stop();
  });

  it('continues with the model the session actually used, not its original launch model', async () => {
    const bridge = installBridge();
    const stop = connect(bridge);
    const create = vi.spyOn(bridge, 'createSession');
    const id = await useSessions.getState().start(OPTIONS);
    useSessions.getState().applyStatus(id, {
      mode: 'auto',
      model: 'claude-sonnet-5-5-high',
      account: 'alice@gmail.com',
      state: 'running',
      conversation_id: 'conv-model',
      message: '',
      updated_at: 1,
    });
    const session = sessions()[0] as Session;

    await resumeSession(session, session.account);

    expect(create).toHaveBeenLastCalledWith(
      expect.objectContaining({
        account: 'auto:Pro',
        model: 'claude-sonnet-5-5-high',
        resume: 'conv-model',
      }),
      expect.any(Function),
    );
    stop();
  });

  it('continues a session an older version saved as rotating in the whole pool, in the group that pool became', async () => {
    const bridge = installBridge();
    const create = vi.spyOn(bridge, 'createSession');
    localStorage.setItem(
      'agy.sessions',
      JSON.stringify([
        {
          id: 's-old',
          title: '旧会话',
          cwd: '/Users/me/demo',
          account: 'auto',
          model: '',
          conversationId: 'conv-old',
          lastAccount: 'alice@gmail.com',
        },
      ]),
    );
    await useSessions.getState().restoreSaved();
    const session = sessions()[0] as Session;
    expect(session).toMatchObject({ account: 'auto:默认', status: { mode: 'auto' } });

    await resumeSession(session, session.account);

    expect(create).toHaveBeenLastCalledWith(
      expect.objectContaining({ account: 'auto:默认', cwd: '/Users/me/demo', resume: 'conv-old' }),
      expect.any(Function),
    );
    expect(loadLaunch().account).toBe('auto:默认');
    expect(sessions().some((item) => item.id === 's-old')).toBe(false);
  });
});

describe('handleMenu', () => {
  it('opens the new-session and accounts dialogs', () => {
    installBridge();

    handleMenu('new-session');
    handleMenu('accounts');

    expect(dialogs().map((dialog) => dialog.kind)).toEqual(['new-session', 'accounts']);
  });

  it('opens the terminal settings, reading them afresh', async () => {
    const bridge = installBridge();
    const status = vi.spyOn(bridge, 'terminalStatus');

    handleMenu('terminal-settings');
    await vi.advanceTimersByTimeAsync(0);

    expect(dialogs()).toEqual([{ kind: 'terminal' }]);
    expect(status).toHaveBeenCalledOnce();
    expect(useTerminal.getState().status).toMatchObject({ supported: true });
  });

  it('closes the visible session, if there is one', async () => {
    installBridge();
    handleMenu('close-session');
    expect(dialogs()).toEqual([]);

    const id = await useSessions.getState().start(OPTIONS);
    handleMenu('close-session');

    expect(dialogs()).toEqual([{ kind: 'close-session', id }]);
  });

  it('steps through the sessions', async () => {
    installBridge();
    const first = await useSessions.getState().start(OPTIONS);
    const second = await useSessions.getState().start(OPTIONS);

    handleMenu('previous-session');
    expect(useSessions.getState().activeId).toBe(first);
    handleMenu('next-session');
    expect(useSessions.getState().activeId).toBe(second);
  });

  it('refreshes quota on request', () => {
    const bridge = installBridge();
    const start = vi.spyOn(bridge, 'startRefresh');

    handleMenu('refresh-quota');

    expect(start).toHaveBeenCalledWith(true);
    expect(useAccounts.getState().refresh).not.toBeNull();
  });

  it('asks to quit', () => {
    const bridge = installBridge();
    const quit = vi.spyOn(bridge, 'quit');

    handleMenu('quit');

    expect(quit).toHaveBeenCalled();
  });
});
