import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { sampleSnapshot } from '../bridge/mock-data';
import { installBridge, resetApp } from '../test/harness';
import { useAccounts } from './accounts';
import { loadPendingResume, savePendingResume } from './prefs';
import { useProxy } from './proxy';
import { useSessions } from './sessions';
import { useUi } from './ui';
import { boot, connect, repairHook, startQuotaTimer } from './wiring';

vi.mock('../terminal/managed', () => import('../test/fakeTerminal'));

const HEALTHY = { agy_installed: true, agy_path: '/Users/me/.local/bin/agy', hook_problem: null };
const bootState = () => useUi.getState().boot;
const toasts = () => useUi.getState().toasts.map((toast) => toast.message);

beforeEach(() => {
  vi.useFakeTimers();
  resetApp();
});

afterEach(() => {
  vi.useRealTimers();
});

describe('boot', () => {
  it('loads everything the first screen needs, reads the network proxy, then opens', async () => {
    const bridge = installBridge({ proxy: { mode: 'auto' } });

    await boot(bridge);

    expect(useProxy.getState().status).toMatchObject({ mode: 'auto' });
    expect(bootState()).toEqual({ phase: 'ready' });
    expect(useUi.getState().home).toBe('/Users/me');
    expect(useAccounts.getState().snapshot?.accounts).toHaveLength(4);
  });

  it('hands the proxy an earlier version kept here to the core before the accounts are read', async () => {
    localStorage.setItem('agy.defaultProxy', JSON.stringify('http://127.0.0.1:7890'));
    const bridge = installBridge();

    await boot(bridge);

    expect(bridge.controls.proxy()).toMatchObject({ mode: 'manual', url: 'http://127.0.0.1:7890' });
    expect(localStorage.getItem('agy.defaultProxy')).toBeNull();
    expect(bootState()).toEqual({ phase: 'ready' });
  });

  it('still opens when the proxy setting cannot be read', async () => {
    const bridge = installBridge();
    vi.spyOn(bridge, 'proxyStatus').mockRejectedValue(new Error('找不到 Agy 核心组件'));

    await boot(bridge);

    expect(bootState()).toEqual({ phase: 'ready' });
    expect(useAccounts.getState().snapshot?.accounts).toHaveLength(4);
  });

  it('stops with an explanation, and the place it looked, when agy is not installed', async () => {
    const bridge = installBridge({ health: { ...HEALTHY, agy_installed: false } });

    await boot(bridge);

    expect(bootState()).toEqual({
      phase: 'blocked',
      title: '没有找到 Antigravity',
      detail:
        '请先安装 Antigravity 命令行工具（agy），再重新打开本应用。已查找：/Users/me/.local/bin/agy，以及 PATH 中的 agy。',
    });
    expect(useAccounts.getState().snapshot).toBeNull();
  });

  it('restores saved sessions with the model their conversation last ran on', async () => {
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
    const bridge = installBridge({
      conversationModels: { 'conv-old': 'claude-sonnet-5-5-high' },
    });

    await boot(bridge);

    expect(useSessions.getState().sessions[0]?.model).toBe('claude-sonnet-5-5-high');
  });

  it('continues the sessions chosen at the last exit with their refreshed models before opening', async () => {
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
    savePendingResume(['s-old']);
    const bridge = installBridge({
      conversationModels: { 'conv-old': 'claude-sonnet-5-5-high' },
    });
    const create = vi.spyOn(bridge, 'createSession');

    await boot(bridge);

    expect(create).toHaveBeenCalledWith(
      expect.objectContaining({
        account: 'auto:Pro',
        model: 'claude-sonnet-5-5-high',
        cwd: '/Users/me/demo',
        resume: 'conv-old',
      }),
      expect.any(Function),
    );
    expect(useSessions.getState().sessions).toHaveLength(1);
    expect(useSessions.getState().sessions[0]?.id).not.toBe('s-old');
    expect(useSessions.getState().activeId).toBe(useSessions.getState().sessions[0]?.id);
    expect(useSessions.getState().sessions[0]?.exitCode).toBeUndefined();
    expect(loadPendingResume()).toEqual([]);
    expect(bootState()).toEqual({ phase: 'ready' });
  });

  it('stops with the reason when something cannot be read', async () => {
    const bridge = installBridge();
    vi.spyOn(bridge, 'accounts').mockRejectedValueOnce(new Error('读取账号失败'));

    await boot(bridge);

    expect(bootState()).toEqual({ phase: 'blocked', title: '无法启动', detail: '读取账号失败' });
  });

  it('flags a hook that stays broken after the automatic repair', async () => {
    const bridge = installBridge({ health: { ...HEALTHY, hook_problem: 'missing' } });
    const installHook = vi.spyOn(bridge, 'installHook');

    await boot(bridge);

    expect(installHook).toHaveBeenCalledOnce();
    expect(useUi.getState().hookProblem).toBe(true);
    expect(toasts()).toEqual([]);
  });

  it('repairs a broken hook at boot without alarming the user', async () => {
    const bridge = installBridge({ health: { ...HEALTHY, hook_problem: 'missing' } });
    vi.spyOn(bridge, 'health')
      .mockResolvedValueOnce({ ...HEALTHY, hook_problem: 'missing' })
      .mockResolvedValue(HEALTHY);
    const installHook = vi.spyOn(bridge, 'installHook');

    await boot(bridge);

    expect(installHook).toHaveBeenCalledOnce();
    expect(useUi.getState().hookProblem).toBe(false);
    expect(bootState()).toEqual({ phase: 'ready' });
    expect(toasts()).toEqual([]);
  });

  it('keeps the banner when the automatic repair fails, and still opens', async () => {
    const bridge = installBridge({ health: { ...HEALTHY, hook_problem: 'missing' } });
    vi.spyOn(bridge, 'installHook').mockRejectedValueOnce(new Error('没有写入权限'));

    await boot(bridge);

    expect(useUi.getState().hookProblem).toBe(true);
    expect(bootState()).toEqual({ phase: 'ready' });
    expect(toasts()).toEqual([]);
  });
});

describe('repairHook', () => {
  it('clears the warning once the hook is installed', async () => {
    const bridge = installBridge();
    useUi.getState().setHookProblem(true);

    await repairHook(bridge);

    expect(useUi.getState().hookProblem).toBe(false);
    expect(toasts()).toEqual(['已启用额度用尽提醒']);
  });

  it('keeps the warning and says so when the hook is still not in place after installing', async () => {
    const bridge = installBridge({ health: { ...HEALTHY, hook_problem: 'missing' } });
    useUi.getState().setHookProblem(true);

    await repairHook(bridge);

    expect(useUi.getState().hookProblem).toBe(true);
    expect(toasts()).toEqual(['自动轮换仍未启用，请检查 agy 设置后重试']);
  });

  it('keeps the warning and says why when installing fails', async () => {
    const bridge = installBridge();
    useUi.getState().setHookProblem(true);
    vi.spyOn(bridge, 'installHook').mockRejectedValueOnce(new Error('没有写入权限'));

    await repairHook(bridge);

    expect(useUi.getState().hookProblem).toBe(true);
    expect(toasts()).toEqual(['没有写入权限']);
  });
});

describe('connect', () => {
  it('passes the backend’s session events on to the sessions', async () => {
    const bridge = installBridge();
    const stop = connect(bridge);
    const id = await useSessions.getState().start({ account: 'auto:Pro', model: '', cwd: '/Users/me/demo' });

    await vi.advanceTimersByTimeAsync(1000);
    expect(useSessions.getState().sessions[0]?.status?.state).toBe('running');

    bridge.writeSession(id, '/exhaust\r');
    expect(useSessions.getState().sessions[0]?.status?.state).toBe('exhausted');
    bridge.writeSession(id, '/exit\r');
    expect(useSessions.getState().sessions[0]?.exitCode).toBe(0);
    stop();
  });

  it('reads the accounts again each time a session reports that a quota ran out', async () => {
    const bridge = installBridge();
    const stop = connect(bridge);
    const id = await useSessions.getState().start({ account: 'auto:Pro', model: '', cwd: '/Users/me/demo' });
    await vi.advanceTimersByTimeAsync(1000);
    const read = vi.spyOn(bridge, 'accounts');

    bridge.writeSession(id, '/exhaust\r');
    await vi.advanceTimersByTimeAsync(0);
    expect(read).toHaveBeenCalledTimes(1);

    // The same news again, and a session that carries on, are no reason to read.
    bridge.writeSession(id, '/exhaust\r');
    bridge.writeSession(id, '继续\r');
    await vi.advanceTimersByTimeAsync(1000);
    expect(useSessions.getState().sessions[0]?.status?.state).toBe('running');
    expect(read).toHaveBeenCalledTimes(1);

    bridge.writeSession(id, '/exhaust\r');
    await vi.advanceTimersByTimeAsync(0);
    expect(read).toHaveBeenCalledTimes(2);
    stop();
  });

  it('reloads the account snapshot when live quota changes, coalescing bursts', async () => {
    const bridge = installBridge();
    const read = vi.spyOn(bridge, 'accounts');
    const stop = connect(bridge);

    bridge.controls.emitQuotaChanged();
    bridge.controls.emitQuotaChanged();
    await vi.advanceTimersByTimeAsync(249);
    expect(read).not.toHaveBeenCalled();
    await vi.advanceTimersByTimeAsync(1);
    expect(read).toHaveBeenCalledTimes(1);
    stop();
  });

  it('does not reload for quota changes while the window is in the background', async () => {
    const bridge = installBridge();
    const read = vi.spyOn(bridge, 'accounts');
    const hasFocusSpy = vi.spyOn(document, 'hasFocus').mockReturnValue(false);
    const stop = connect(bridge);

    bridge.controls.emitQuotaChanged();
    await vi.advanceTimersByTimeAsync(1000);

    expect(read).not.toHaveBeenCalled();
    hasFocusSpy.mockRestore();
    stop();
  });

  it('opens the dialogs the menu asks for', () => {
    const bridge = installBridge();
    const stop = connect(bridge);

    bridge.controls.emitMenu('accounts');
    bridge.controls.emitMenu('new-session');

    expect(useUi.getState().dialogs.map((dialog) => dialog.kind)).toEqual(['accounts', 'new-session']);
    stop();
  });

  it('stops listening once disconnected', () => {
    const bridge = installBridge();
    connect(bridge)();

    bridge.controls.emitMenu('accounts');

    expect(useUi.getState().dialogs).toEqual([]);
  });
});

describe('startQuotaTimer', () => {
  it('refreshes quota every few minutes while the app is ready', async () => {
    const bridge = installBridge();
    const start = vi.spyOn(bridge, 'startRefresh');
    useUi.getState().setBoot({ phase: 'ready' });
    const stop = startQuotaTimer();

    await vi.advanceTimersByTimeAsync(5 * 60_000);
    expect(start).toHaveBeenCalledTimes(1);

    stop();
    useAccounts.getState().handleRefresh({ event: 'exit', code: 0 });
    await vi.advanceTimersByTimeAsync(10 * 60_000);
    expect(start).toHaveBeenCalledTimes(1);
  });

  it('does nothing before the app is ready', async () => {
    const bridge = installBridge();
    const start = vi.spyOn(bridge, 'startRefresh');
    const stop = startQuotaTimer();

    await vi.advanceTimersByTimeAsync(10 * 60_000);

    expect(start).not.toHaveBeenCalled();
    stop();
  });

  it('refreshes when the window comes back after a long time away', async () => {
    const bridge = installBridge();
    const start = vi.spyOn(bridge, 'startRefresh');
    const read = vi.spyOn(bridge, 'accounts');
    useUi.getState().setBoot({ phase: 'ready' });
    const stop = startQuotaTimer();

    window.dispatchEvent(new Event('focus'));
    await vi.advanceTimersByTimeAsync(0);

    expect(start).toHaveBeenCalledTimes(1);
    expect(read).toHaveBeenCalledTimes(1);
    stop();
  });

  it('refreshes at once when a pending warmup is found while the window is unfocused', async () => {
    const snapshot = sampleSnapshot();
    const alice = snapshot.accounts[0];
    if (alice === undefined) throw new Error('sample snapshot has no alice');
    alice.warmup = { gemini: { status: 'pending' } };
    const bridge = installBridge({ snapshot });
    const start = vi.spyOn(bridge, 'startRefresh');
    const hasFocusSpy = vi.spyOn(document, 'hasFocus').mockReturnValue(false);
    await useAccounts.getState().load();
    useUi.getState().setBoot({ phase: 'ready' });
    const stop = startQuotaTimer();

    await vi.advanceTimersByTimeAsync(5 * 60_000);

    expect(start).toHaveBeenCalledTimes(1);
    hasFocusSpy.mockRestore();
    stop();
  });

  it('stays silent overnight when the window is unfocused or hidden', async () => {
    const bridge = installBridge();
    const start = vi.spyOn(bridge, 'startRefresh');
    const hasFocusSpy = vi.spyOn(document, 'hasFocus').mockReturnValue(false);
    useUi.getState().setBoot({ phase: 'ready' });
    const stop = startQuotaTimer();

    await vi.advanceTimersByTimeAsync(30 * 60_000);
    window.dispatchEvent(new Event('focus'));
    expect(start).not.toHaveBeenCalled();

    hasFocusSpy.mockReturnValue(true);
    document.dispatchEvent(new Event('visibilitychange'));
    expect(start).toHaveBeenCalledTimes(1);

    useAccounts.getState().handleRefresh({ event: 'exit', code: 0 });
    await vi.advanceTimersByTimeAsync(4 * 60_000);
    window.dispatchEvent(new Event('focus'));
    expect(start).toHaveBeenCalledTimes(1);

    hasFocusSpy.mockRestore();
    stop();
  });
});
