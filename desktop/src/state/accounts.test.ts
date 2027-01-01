import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { account } from '../bridge/mock-data';
import { installBridge, resetApp } from '../test/harness';
import { accountOf, useAccounts } from './accounts';
import { useUi } from './ui';

const snapshot = () => useAccounts.getState().snapshot;
const toasts = () => useUi.getState().toasts.map((toast) => toast.message);

beforeEach(() => {
  vi.useFakeTimers();
  resetApp();
});

afterEach(() => {
  vi.useRealTimers();
});

describe('load', () => {
  it('reads the accounts and gives each its own colour, remembered for next time', async () => {
    installBridge();

    await useAccounts.getState().load();

    const emails = snapshot()?.accounts.map((account) => account.email) ?? [];
    expect(emails).toEqual(['alice@gmail.com', 'bob.work@gmail.com', 'carol@gmail.com', 'dave@gmail.com']);
    const { colors } = useAccounts.getState();
    expect(new Set(emails.map((email) => colors[email])).size).toBe(emails.length);
    expect(JSON.parse(localStorage.getItem('agy.colors') ?? '{}')).toEqual(colors);
  });

  it('keeps the colour an account already has when others come and go', async () => {
    const bridge = installBridge();
    await useAccounts.getState().load();
    const before = useAccounts.getState().colors['carol@gmail.com'];

    await bridge.removeAccount('alice@gmail.com');
    await useAccounts.getState().reload();

    expect(useAccounts.getState().colors['carol@gmail.com']).toBe(before);
  });
});

describe('reload', () => {
  it('reads one at a time, and ends on what the backend holds after the last request', async () => {
    const bridge = installBridge();
    await useAccounts.getState().load();
    // A read shows the accounts as they were when it began, and is answered only when told to.
    const read = bridge.accounts;
    const waiting: Array<() => void> = [];
    const reads = vi.spyOn(bridge, 'accounts').mockImplementation(async () => {
      const seen = await read();
      await new Promise<void>((resolve) => waiting.push(resolve));
      return seen;
    });
    const answerOldest = async () => {
      waiting.shift()?.();
      await vi.advanceTimersByTimeAsync(0);
    };

    const first = useAccounts.getState().reload();
    await bridge.removeAccount('alice@gmail.com');
    const second = useAccounts.getState().reload();
    let secondDone = false;
    void second.then(() => {
      secondDone = true;
    });
    await vi.advanceTimersByTimeAsync(0);
    expect(reads).toHaveBeenCalledTimes(1);

    await answerOldest();
    expect(reads).toHaveBeenCalledTimes(2);
    expect(secondDone).toBe(false);

    await answerOldest();
    await Promise.all([first, second]);
    expect(accountOf(snapshot(), 'alice@gmail.com')).toBeUndefined();
  });

  it('answers a burst of requests with one read and one more', async () => {
    const bridge = installBridge();
    await useAccounts.getState().load();
    const reads = vi.spyOn(bridge, 'accounts');

    await Promise.all(Array.from({ length: 5 }, () => useAccounts.getState().reload()));

    expect(reads).toHaveBeenCalledTimes(2);
  });

  it('lets a run of progress events share reads', async () => {
    const bridge = installBridge();
    await useAccounts.getState().load();
    const reads = vi.spyOn(bridge, 'accounts');

    for (let position = 1; position <= 4; position += 1) {
      useAccounts.getState().handleRefresh({ event: 'progress', position, total: 4, email: 'bob.work@gmail.com' });
    }
    await vi.advanceTimersByTimeAsync(0);

    expect(reads).toHaveBeenCalledTimes(2);
  });

  it('keeps going after a failed read, and reads again on the next request', async () => {
    const bridge = installBridge();
    await useAccounts.getState().load();
    const reads = vi.spyOn(bridge, 'accounts').mockRejectedValueOnce(new Error('核心没有回应'));

    await Promise.all([useAccounts.getState().reload(), useAccounts.getState().reload()]);
    expect(reads).toHaveBeenCalledTimes(2);
    expect(toasts()).toEqual(['核心没有回应']);

    await useAccounts.getState().reload();
    expect(reads).toHaveBeenCalledTimes(3);
  });
});

describe('remove', () => {
  it('drops the account from the list', async () => {
    installBridge();
    await useAccounts.getState().load();

    await useAccounts.getState().remove('dave@gmail.com');

    expect(accountOf(snapshot(), 'dave@gmail.com')).toBeUndefined();
  });

  it('reports a failure and keeps the list', async () => {
    const bridge = installBridge();
    await useAccounts.getState().load();
    vi.spyOn(bridge, 'removeAccount').mockRejectedValueOnce(new Error('移除失败'));

    await useAccounts.getState().remove('dave@gmail.com');

    expect(accountOf(snapshot(), 'dave@gmail.com')).toBeDefined();
    expect(toasts()).toEqual(['移除失败']);
  });
});

describe('openCountryPage', () => {
  it('says so when the browser cannot be opened', async () => {
    const bridge = installBridge();
    vi.spyOn(bridge, 'openUrl').mockRejectedValueOnce(new Error('not allowed'));

    await useAccounts.getState().openCountryPage('alice@gmail.com');

    expect(toasts()).toEqual(['没能打开链接']);
  });
});

describe('refreshQuota', () => {
  it('runs one refresh at a time', async () => {
    const bridge = installBridge();
    const start = vi.spyOn(bridge, 'startRefresh');

    await useAccounts.getState().refreshQuota(false);
    await useAccounts.getState().refreshQuota(true);

    expect(start).toHaveBeenCalledTimes(1);
  });

  it('follows the refresh from progress to the end', async () => {
    installBridge();
    await useAccounts.getState().load();

    useAccounts.getState().handleRefresh({ event: 'progress', position: 2, total: 4, email: 'bob.work@gmail.com' });
    expect(useAccounts.getState().refresh).toEqual({ position: 2, total: 4 });

    useAccounts.getState().handleRefresh({ event: 'exit', code: 0 });
    expect(useAccounts.getState().refresh).toBeNull();
    expect(useAccounts.getState().refreshedAt).toBeGreaterThan(0);
  });

  it('tries again later when a starting session had priority', async () => {
    const bridge = installBridge();
    const start = vi.spyOn(bridge, 'startRefresh');
    await useAccounts.getState().refreshQuota(false);
    useAccounts.getState().handleRefresh({ event: 'yielded' });
    useAccounts.getState().handleRefresh({ event: 'exit', code: 0 });
    expect(start).toHaveBeenCalledTimes(1);

    await vi.advanceTimersByTimeAsync(20_000);

    expect(start).toHaveBeenCalledTimes(2);
  });

  it('starts a refresh at once when a pending warmup is ready, even with a fresh cache and unfocused window', async () => {
    const freshChecked = Date.now() / 1000 - 10 * 60;
    const snapshot = {
      slot_email: 'alice@gmail.com',
      accounts: [
        account('alice@gmail.com', {
          quota: { state: 'ok', checked_at: freshChecked },
          warmup: { gemini: { status: 'pending' } },
        }),
      ],
    };
    const bridge = installBridge({ snapshot });
    const start = vi.spyOn(bridge, 'startRefresh');
    const hasFocusSpy = vi.spyOn(document, 'hasFocus').mockReturnValue(false);
    await useAccounts.getState().load();

    await useAccounts.getState().refreshQuota(false);

    expect(start).toHaveBeenCalledTimes(1);
    expect(start).toHaveBeenCalledWith(false);
    hasFocusSpy.mockRestore();
  });

  it('does not start early for a pending warmup still cooling down or already warming', async () => {
    const freshChecked = Date.now() / 1000 - 10 * 60;
    const snapshot = {
      slot_email: 'alice@gmail.com',
      accounts: [
        account('alice@gmail.com', {
          quota: { state: 'ok', checked_at: freshChecked },
          warmup: {
            gemini: { status: 'pending', retry_at: Date.now() / 1000 + 120 },
            claude: { status: 'warming' },
          },
        }),
      ],
    };
    const bridge = installBridge({ snapshot });
    const start = vi.spyOn(bridge, 'startRefresh');
    const hasFocusSpy = vi.spyOn(document, 'hasFocus').mockReturnValue(false);
    await useAccounts.getState().load();

    await useAccounts.getState().refreshQuota(false);

    expect(start).not.toHaveBeenCalled();
    hasFocusSpy.mockRestore();
  });

  it('reloads accounts when the core announces a warmup start', async () => {
    const bridge = installBridge();
    await useAccounts.getState().load();
    const reads = vi.spyOn(bridge, 'accounts');

    useAccounts.getState().handleRefresh({ event: 'warmup', email: 'alice@gmail.com' });
    await vi.advanceTimersByTimeAsync(0);

    expect(reads).toHaveBeenCalledTimes(1);
  });

  it('skips automatic refresh when window is inactive or cache is still fresh', async () => {
    const freshChecked = Date.now() / 1000 - 10 * 60;
    const bridge = installBridge({
      snapshot: {
        slot_email: 'alice@gmail.com',
        accounts: [account('alice@gmail.com', { quota: { state: 'ok', checked_at: freshChecked } })],
      },
    });
    const start = vi.spyOn(bridge, 'startRefresh');
    await useAccounts.getState().load();

    await useAccounts.getState().refreshQuota(false);
    expect(start).not.toHaveBeenCalled();

    await useAccounts.getState().refreshQuota(true);
    expect(start).toHaveBeenCalledTimes(1);
    useAccounts.getState().handleRefresh({ event: 'exit', code: 0 });

    useAccounts.setState({ snapshot: null, refreshedAt: 0 });
    const hasFocusSpy = vi.spyOn(document, 'hasFocus').mockReturnValue(false);
    await useAccounts.getState().refreshQuota(false);
    expect(start).toHaveBeenCalledTimes(1);
    hasFocusSpy.mockRestore();
  });

  it('cancels yielded retry when window goes inactive before retry timer fires', async () => {
    const bridge = installBridge();
    const start = vi.spyOn(bridge, 'startRefresh');
    const hasFocusSpy = vi.spyOn(document, 'hasFocus').mockReturnValue(true);

    await useAccounts.getState().refreshQuota(false);
    useAccounts.getState().handleRefresh({ event: 'yielded' });
    useAccounts.getState().handleRefresh({ event: 'exit', code: 0 });
    expect(useAccounts.getState().refreshedAt).toBe(0);

    hasFocusSpy.mockReturnValue(false);
    await vi.advanceTimersByTimeAsync(20_000);
    expect(start).toHaveBeenCalledTimes(1);
    hasFocusSpy.mockRestore();
  });

  it('lets go and says why when the refresh cannot start', async () => {
    const bridge = installBridge();
    vi.spyOn(bridge, 'startRefresh').mockRejectedValueOnce(new Error('找不到核心程序'));

    await useAccounts.getState().refreshQuota(false);

    expect(useAccounts.getState().refresh).toBeNull();
    expect(toasts()).toEqual(['找不到核心程序']);
  });

  it('notifies the user to re-login when manual refresh sees expired credentials', async () => {
    installBridge();
    await useAccounts.getState().refreshQuota(true);
    useAccounts.getState().handleRefresh({ event: 'exit', code: 0 });
    await vi.waitFor(() => {
      expect(toasts()).toEqual(['账号登录已失效（dave），请到账号管理重新登录']);
    });
  });

  it('notifies success when manual refresh finishes with all accounts healthy', async () => {
    installBridge({
      snapshot: {
        slot_email: 'alice@gmail.com',
        accounts: [account('alice@gmail.com')],
      },
    });
    await useAccounts.getState().refreshQuota(true);
    useAccounts.getState().handleRefresh({ event: 'exit', code: 0 });
    await vi.waitFor(() => {
      expect(toasts()).toEqual(['已刷新全部账号额度']);
    });
  });
});

describe('verifyAccount', () => {
  it('checks the account at once, however recently everything was checked', async () => {
    const bridge = installBridge();
    const start = vi.spyOn(bridge, 'startRefresh');
    useAccounts.setState({ refreshedAt: Date.now() });

    await useAccounts.getState().verifyAccount('dave@gmail.com');

    expect(start).toHaveBeenCalledWith(true, 'dave@gmail.com');
  });

  it('starts the check as soon as the refresh that was running ends', async () => {
    const bridge = installBridge();
    const start = vi.spyOn(bridge, 'startRefresh');
    await useAccounts.getState().refreshQuota(true);

    await useAccounts.getState().verifyAccount('dave@gmail.com');
    expect(start).toHaveBeenCalledTimes(1);

    useAccounts.getState().handleRefresh({ event: 'exit', code: 0 });
    expect(start).toHaveBeenCalledTimes(2);
    expect(start).toHaveBeenLastCalledWith(true, 'dave@gmail.com');
    expect(useAccounts.getState().refresh).toEqual({
      position: 0,
      total: 0,
      targetEmail: 'dave@gmail.com',
    });
  });

  it('checks each waiting account once, one refresh after the other', async () => {
    const bridge = installBridge();
    const start = vi.spyOn(bridge, 'startRefresh');
    await useAccounts.getState().refreshQuota(true);

    await useAccounts.getState().verifyAccount('dave@gmail.com');
    await useAccounts.getState().verifyAccount('carol@gmail.com');
    await useAccounts.getState().verifyAccount('dave@gmail.com');
    for (let ended = 0; ended < 3; ended += 1) {
      useAccounts.getState().handleRefresh({ event: 'exit', code: 0 });
    }

    expect(start.mock.calls).toEqual([[true], [true, 'dave@gmail.com'], [true, 'carol@gmail.com']]);
  });

  it('drops the waiting checks when the core cannot start', async () => {
    const bridge = installBridge();
    const start = vi.spyOn(bridge, 'startRefresh');
    await useAccounts.getState().refreshQuota(true);
    await useAccounts.getState().verifyAccount('dave@gmail.com');
    await useAccounts.getState().verifyAccount('carol@gmail.com');
    start.mockRejectedValueOnce(new Error('找不到核心程序'));

    useAccounts.getState().handleRefresh({ event: 'exit', code: 0 });
    await vi.waitFor(() => {
      expect(useAccounts.getState().refresh).toBeNull();
    });
    await useAccounts.getState().refreshQuota(true);
    useAccounts.getState().handleRefresh({ event: 'exit', code: 0 });

    expect(start.mock.calls).toEqual([[true], [true, 'dave@gmail.com'], [true]]);
  });
});
