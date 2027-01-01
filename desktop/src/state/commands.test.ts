import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { Session } from '../domain/types';
import { loadLaunch, loadPendingResume, loadSavedSessions, savePendingResume } from './prefs';
import { installBridge, resetApp } from '../test/harness';
import {
  applyUpdateNow,
  handleMenu,
  openAccounts,
  quitNow,
  requestCloseSession,
  requestQuit,
  resumePendingSessions,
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

describe('openAccounts', () => {
  it('opens Account Management focused on the account asked for, or unfocused', () => {
    openAccounts(' bob@example.com ');
    expect(dialogs()).toEqual([{ kind: 'accounts', focus: 'bob@example.com' }]);

    useUi.setState({ dialogs: [] });
    openAccounts();
    expect(dialogs()).toEqual([{ kind: 'accounts' }]);
  });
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
  it('quits straight away when nothing is running, without consuming an unchosen pending list', () => {
    const bridge = installBridge();
    const quit = vi.spyOn(bridge, 'quit');
    savePendingResume(['old']);

    requestQuit();

    expect(quit).toHaveBeenCalledTimes(1);
    expect(dialogs()).toEqual([]);
    expect(loadPendingResume()).toEqual(['old']);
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

describe('exit choices', () => {
  it('stores the chosen sessions before quitting', async () => {
    const bridge = installBridge();
    const quit = vi.spyOn(bridge, 'quit').mockResolvedValue(undefined);

    await quitNow(['s1', 's2']);

    expect(quit).toHaveBeenCalledTimes(1);
    expect(loadPendingResume()).toEqual(['s1', 's2']);
  });

  it('clears an explicitly chosen list when quitting fails, and says why', async () => {
    const bridge = installBridge();
    vi.spyOn(bridge, 'quit').mockRejectedValueOnce(new Error('退出失败'));

    await quitNow(['s1']);

    expect(loadPendingResume()).toEqual([]);
    expect(useUi.getState().toasts.map((toast) => toast.message)).toEqual(['退出失败']);
  });

  it('records an empty explicit choice, meaning no session continues next time', async () => {
    const bridge = installBridge();
    const quit = vi.spyOn(bridge, 'quit').mockResolvedValue(undefined);
    savePendingResume(['old']);

    await quitNow([]);

    expect(quit).toHaveBeenCalledTimes(1);
    expect(loadPendingResume()).toEqual([]);
  });

  it('leaves an unchosen pending list alone when a direct quit fails', async () => {
    const bridge = installBridge();
    vi.spyOn(bridge, 'quit').mockRejectedValueOnce(new Error('退出失败'));
    savePendingResume(['old']);

    await quitNow();

    expect(loadPendingResume()).toEqual(['old']);
    expect(useUi.getState().toasts.map((toast) => toast.message)).toEqual(['退出失败']);
  });

  it('stores the chosen sessions before an update restart, and clears them when it fails', async () => {
    const RELEASE = {
      version: '1.0.2',
      url: 'https://github.com/lyleway/agy-tools/releases/tag/v1.0.2',
      download_url:
        'https://github.com/lyleway/agy-tools/releases/download/v1.0.2/Agy-Manager-macOS-arm64.tar.gz',
      sha256: '0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef',
    };
    const bridge = installBridge();
    const apply = vi.spyOn(bridge, 'applyUpdate').mockResolvedValue(undefined);
    useUi.getState().setUpdateState({ kind: 'ready', update: RELEASE });

    await applyUpdateNow(['s1']);
    expect(apply).toHaveBeenCalledTimes(1);
    expect(loadPendingResume()).toEqual(['s1']);

    apply.mockRejectedValueOnce(new Error('更新失败'));
    useUi.getState().setUpdateState({ kind: 'ready', update: RELEASE });
    await applyUpdateNow(['s2']);

    expect(loadPendingResume()).toEqual([]);
    expect(useUi.getState().updateState).toEqual({
      kind: 'error',
      update: RELEASE,
      message: '更新失败',
    });
  });

  it('keeps an unconsumed choice when updating without running sessions', async () => {
    const RELEASE = {
      version: '1.0.2',
      url: 'https://github.com/lyleway/agy-tools/releases/tag/v1.0.2',
      download_url:
        'https://github.com/lyleway/agy-tools/releases/download/v1.0.2/Agy-Manager-macOS-arm64.tar.gz',
      sha256: '0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef',
    };
    const bridge = installBridge();
    vi.spyOn(bridge, 'applyUpdate').mockResolvedValue(undefined);
    useUi.getState().setUpdateState({ kind: 'ready', update: RELEASE });
    savePendingResume(['s1']);

    await applyUpdateNow();

    expect(loadPendingResume()).toEqual(['s1']);
  });
});

describe('resumePendingSessions', () => {
  it('continues only the chosen saved sessions and consumes the choice once', async () => {
    localStorage.setItem(
      'agy.sessions',
      JSON.stringify([
        {
          id: 's1',
          title: '新会话',
          customTitle: '自动续聊',
          cwd: '/Users/me/a',
          account: 'alice@gmail.com',
          model: 'claude-sonnet-4-6',
          proxy: 'socks5://127.0.0.1:1080',
          conversationId: 'conv-1',
          lastAccount: 'alice@gmail.com',
        },
        {
          id: 's2',
          title: '旧会话',
          cwd: '/Users/me/b',
          account: 'auto:Pro',
          model: '',
          conversationId: 'conv-2',
          lastAccount: 'bob.work@gmail.com',
        },
      ]),
    );
    savePendingResume(['s1', 'missing']);
    const bridge = installBridge();
    const create = vi.spyOn(bridge, 'createSession');
    await useSessions.getState().restoreSaved();

    await resumePendingSessions();

    expect(create).toHaveBeenCalledTimes(1);
    expect(create).toHaveBeenCalledWith(
      expect.objectContaining({
        account: 'alice@gmail.com',
        model: 'claude-sonnet-4-6',
        cwd: '/Users/me/a',
        resume: 'conv-1',
        proxy: 'socks5://127.0.0.1:1080',
      }),
      expect.any(Function),
    );
    expect(sessions().some((session) => session.id === 's1')).toBe(false);
    expect(sessions().find((session) => session.id === 's2')).toMatchObject({ exitCode: null });
    expect(sessions().find((session) => session.id !== 's2')).toMatchObject({
      title: '自动续聊',
      customTitle: '自动续聊',
    });
    expect(sessions().find((session) => session.id !== 's2')?.exitCode).toBeUndefined();
    expect(loadPendingResume()).toEqual([]);
    expect(loadSavedSessions().some((session) => session.id === 's1')).toBe(false);
    expect(loadSavedSessions()).toEqual(
      expect.arrayContaining([
        expect.objectContaining({
          conversationId: 'conv-1',
          account: 'alice@gmail.com',
          model: 'claude-sonnet-4-6',
          proxy: 'socks5://127.0.0.1:1080',
          customTitle: '自动续聊',
        }),
      ]),
    );

    await resumePendingSessions();
    expect(create).toHaveBeenCalledTimes(1);
  });

  it('keeps a failed session as an ended placeholder and still continues the others', async () => {
    localStorage.setItem(
      'agy.sessions',
      JSON.stringify([
        {
          id: 'bad',
          title: '坏会话',
          cwd: '/missing',
          account: 'alice@gmail.com',
          model: '',
          conversationId: 'conv-bad',
          lastAccount: 'alice@gmail.com',
        },
        {
          id: 'good',
          title: '好会话',
          cwd: '/Users/me/demo',
          account: 'bob.work@gmail.com',
          model: '',
          conversationId: 'conv-good',
          lastAccount: 'bob.work@gmail.com',
        },
      ]),
    );
    savePendingResume(['bad', 'good']);
    const bridge = installBridge();
    const create = vi.spyOn(bridge, 'createSession');
    await useSessions.getState().restoreSaved();

    await resumePendingSessions();

    expect(create).toHaveBeenCalledTimes(2);
    expect(sessions().find((session) => session.id === 'bad')).toMatchObject({ exitCode: null });
    expect(sessions().some((session) => session.id === 'good')).toBe(false);
    expect(sessions().find((session) => session.id !== 'bad')?.exitCode).toBeUndefined();
    expect(useUi.getState().toasts.map((toast) => toast.message)).toEqual(['找不到工作目录']);
    expect(loadPendingResume()).toEqual([]);
  });

  it('keeps saved tab order when several sessions resume on top at boot', async () => {
    localStorage.setItem(
      'agy.sessions',
      JSON.stringify([
        {
          id: 's-one',
          title: '第一个',
          cwd: '/Users/me/demo',
          account: 'auto:Pro',
          model: '',
          conversationId: 'conv-one',
          lastAccount: 'alice@gmail.com',
        },
        {
          id: 's-two',
          title: '第二个',
          cwd: '/Users/me/demo',
          account: 'auto:Pro',
          model: '',
          conversationId: 'conv-two',
          lastAccount: 'alice@gmail.com',
        },
      ]),
    );
    savePendingResume(['s-one', 's-two']);
    installBridge();
    await useSessions.getState().restoreSaved();

    await resumePendingSessions();

    expect(sessions()).toHaveLength(2);
    expect(sessions().map((session) => session.resumeConversationId)).toEqual(['conv-one', 'conv-two']);
    expect(useSessions.getState().activeId).toBe(sessions()[0]?.id);
  });

  it('does not resume a session the backend still runs after a window reload', async () => {
    const bridge = installBridge();
    const stop = connect(bridge);
    const id = await useSessions.getState().start(OPTIONS);
    await vi.advanceTimersByTimeAsync(1000);
    savePendingResume([id]);
    const create = vi.spyOn(bridge, 'createSession');
    useSessions.setState(useSessions.getInitialState(), true);
    await useSessions.getState().restoreSaved();

    await resumePendingSessions();

    expect(create).not.toHaveBeenCalled();
    expect(sessions()).toHaveLength(1);
    expect(sessions()[0]).toMatchObject({ id, exitCode: undefined });
    expect(loadPendingResume()).toEqual([]);
    stop();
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
    const resumed = sessions()[0] as Session;
    expect(resumed.status).toBeNull();
    expect(loadSavedSessions()).toEqual([
      expect.objectContaining({
        id: resumed.id,
        conversationId: conversation,
        account: 'carol@gmail.com',
        proxy: 'socks5://127.0.0.1:1080',
      }),
    ]);
    stop();
  });

  it('carries the custom name to the reopened session without sending it to the backend', async () => {
    const bridge = installBridge();
    const stop = connect(bridge);
    const create = vi.spyOn(bridge, 'createSession');
    const id = await useSessions.getState().start(OPTIONS);
    await vi.advanceTimersByTimeAsync(1000);
    useSessions.getState().rename(id, '登录排查');
    const session = sessions()[0] as Session;

    const resumedId = await resumeSession(session, 'carol@gmail.com');

    expect(create.mock.calls.at(-1)?.[0]).not.toHaveProperty('customTitle');
    expect(sessions().find((item) => item.id === resumedId)).toMatchObject({
      title: '登录排查',
      customTitle: '登录排查',
    });
    expect(loadSavedSessions()).toEqual([
      expect.objectContaining({
        id: resumedId,
        title: 'demo',
        customTitle: '登录排查',
        conversationId: session.status?.conversation_id,
      }),
    ]);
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
