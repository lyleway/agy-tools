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
import { useUi } from './ui';
import { connect } from './wiring';

const OPTIONS = { account: 'auto', model: 'claude-sonnet-4-6', cwd: '/Users/me/demo' };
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
    await bridge.sendAcpCommand(id, { cmd: 'prompt', turn_id: 't-exit', text: '/exit', attachments: [] });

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
  it('switches live ready sessions in-place and supports force-restarting with load_id and proxy', async () => {
    const bridge = installBridge();
    const stop = connect(bridge);
    const create = vi.spyOn(bridge, 'createSession');
    const id = await useSessions.getState().start({ ...OPTIONS, proxy: 'socks5://127.0.0.1:1080' });
    await vi.advanceTimersByTimeAsync(1000);
    const session = sessions()[0] as Session;
    const conversation = session.status?.conversation_id ?? '';
    expect(conversation).not.toBe('');

    await resumeSession(session, 'carol@gmail.com');
    expect(bridge.controls.sentCommands.get(id)).toEqual([
      { cmd: 'set_mode', mode: 'pinned' },
      { cmd: 'switch_account', account: 'carol@gmail.com' },
    ]);
    expect(create).toHaveBeenCalledTimes(1);

    await resumeSession(session, 'carol@gmail.com', true);
    expect(create).toHaveBeenLastCalledWith(
      expect.objectContaining({
        account: 'carol@gmail.com',
        cwd: '/Users/me/demo',
        load_id: conversation,
        proxy: 'socks5://127.0.0.1:1080',
      }),
      expect.any(Function),
    );
    expect(sessions().map((item) => item.account)).toEqual(['carol@gmail.com']);
    expect(sessions().map((item) => item.proxy)).toEqual(['socks5://127.0.0.1:1080']);
    expect(sessions().some((item) => item.id === id)).toBe(false);
    stop();
  });

  it('toggles live session into auto mode without interrupting healthy active account, while exhausted auto triggers switch', async () => {
    const bridge = installBridge();
    const stop = connect(bridge);
    const id = await useSessions.getState().start({ ...OPTIONS, account: 'alice@gmail.com' });
    await vi.advanceTimersByTimeAsync(1000);
    const healthy = sessions()[0] as Session;

    await resumeSession(healthy, 'auto');
    expect(bridge.controls.sentCommands.get(id)).toEqual([{ cmd: 'set_mode', mode: 'auto' }]);

    await bridge.sendAcpCommand(id, { cmd: 'prompt', turn_id: 'ex', text: '/exhaust', attachments: [] });
    const exhausted = sessions()[0] as Session;
    bridge.controls.sentCommands.set(id, []);
    await resumeSession(exhausted, 'auto');
    expect(bridge.controls.sentCommands.get(id)).toEqual([
      { cmd: 'set_mode', mode: 'auto' },
      { cmd: 'switch_account', account: 'auto' },
    ]);
    stop();
  });
});

describe('handleMenu', () => {
  it('opens the new-session and accounts dialogs', () => {
    installBridge();

    handleMenu('new-session');
    handleMenu('accounts');

    expect(dialogs().map((dialog) => dialog.kind)).toEqual(['new-session', 'accounts']);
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
