import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { AppSwitchStatus } from '../bridge';
import { installBridge, resetApp } from '../test/harness';
import { useAccounts } from './accounts';
import { useUi } from './ui';

const appEmail = () => useAccounts.getState().snapshot?.app_email;
const toasts = () =>
  useUi.getState().toasts.map((toast) => ({ message: toast.message, tone: toast.tone }));

beforeEach(() => {
  vi.useFakeTimers();
  resetApp();
});

afterEach(() => {
  vi.useRealTimers();
});

describe('switchApp', () => {
  it('switches an app that is not running at once and shows the account it uses now', async () => {
    installBridge();
    await useAccounts.getState().load();
    expect(appEmail()).toBe('bob.work@gmail.com');

    await useAccounts.getState().switchApp('alice@gmail.com');

    expect(appEmail()).toBe('alice@gmail.com');
    expect(toasts()).toEqual([
      { message: '已让 Antigravity 使用 alice，下次打开时生效', tone: 'success' },
    ]);
    expect(useUi.getState().dialogs).toEqual([]);
    expect(useAccounts.getState().appSwitching).toBeNull();
  });

  it('switches a running app in place, without asking or quitting it', async () => {
    const bridge = installBridge({ app: 'live' });
    await useAccounts.getState().load();
    const asked = vi.spyOn(bridge, 'switchApp');

    await useAccounts.getState().switchApp('alice@gmail.com');

    expect(asked).toHaveBeenCalledExactlyOnceWith('alice@gmail.com', false);
    expect(appEmail()).toBe('alice@gmail.com');
    expect(toasts()).toEqual([{ message: 'Antigravity 已换成 alice，无需重启', tone: 'success' }]);
    expect(useUi.getState().dialogs).toEqual([]);
  });

  it('asks before quitting a running app that cannot switch in place, and changes nothing meanwhile', async () => {
    const bridge = installBridge({ app: 'reopen' });
    await useAccounts.getState().load();
    const asked = vi.spyOn(bridge, 'switchApp');

    await useAccounts.getState().switchApp('alice@gmail.com');

    expect(asked).toHaveBeenCalledExactlyOnceWith('alice@gmail.com', false);
    expect(useUi.getState().dialogs).toEqual([{ kind: 'switch-app', email: 'alice@gmail.com' }]);
    expect(appEmail()).toBe('bob.work@gmail.com');
    expect(toasts()).toEqual([]);
    expect(useAccounts.getState().appSwitching).toBeNull();
  });

  it('quits and reopens a running app once the user has agreed', async () => {
    installBridge({ app: 'reopen' });
    await useAccounts.getState().load();

    await useAccounts.getState().switchApp('alice@gmail.com', true);

    expect(appEmail()).toBe('alice@gmail.com');
    expect(toasts()).toEqual([
      { message: 'Antigravity 已重新打开，现在使用 alice', tone: 'success' },
    ]);
    expect(useUi.getState().dialogs).toEqual([]);
  });

  it('says so when the app already uses the account, and quits nothing', async () => {
    installBridge({ app: 'reopen' });
    await useAccounts.getState().load();

    await useAccounts.getState().switchApp('bob.work@gmail.com');

    expect(toasts()).toEqual([{ message: 'Antigravity 已经在使用 bob.work', tone: 'success' }]);
    expect(useUi.getState().dialogs).toEqual([]);
  });

  it('reports a failure in the backend’s own words and reads the accounts again', async () => {
    const bridge = installBridge();
    await useAccounts.getState().load();
    const failure = '账号已经切换，但 Antigravity 没能自动打开，请自己打开它';
    vi.spyOn(bridge, 'switchApp').mockRejectedValueOnce(new Error(failure));
    const reads = vi.spyOn(bridge, 'accounts');

    await useAccounts.getState().switchApp('alice@gmail.com', true);

    expect(toasts()).toEqual([{ message: failure, tone: 'error' }]);
    expect(reads).toHaveBeenCalledOnce();
    expect(useAccounts.getState().appSwitching).toBeNull();
  });

  it('does not read the accounts again while only waiting for the user’s agreement', async () => {
    const bridge = installBridge({ app: 'reopen' });
    await useAccounts.getState().load();
    const reads = vi.spyOn(bridge, 'accounts');

    await useAccounts.getState().switchApp('alice@gmail.com');

    expect(reads).not.toHaveBeenCalled();
  });

  it('ignores a second request while one is under way', async () => {
    const bridge = installBridge();
    await useAccounts.getState().load();
    let finish: (status: AppSwitchStatus) => void = () => undefined;
    const switching = vi.spyOn(bridge, 'switchApp').mockImplementation(
      () =>
        new Promise((resolve) => {
          finish = resolve;
        }),
    );

    const first = useAccounts.getState().switchApp('alice@gmail.com');
    expect(useAccounts.getState().appSwitching).toBe('alice@gmail.com');
    await useAccounts.getState().switchApp('carol@gmail.com');
    expect(switching).toHaveBeenCalledOnce();

    finish('switched');
    await first;
    expect(useAccounts.getState().appSwitching).toBeNull();
  });
});
