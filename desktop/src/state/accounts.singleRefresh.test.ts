import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { account } from '../bridge/mock-data';
import type { Account } from '../domain/types';
import { installBridge, resetApp } from '../test/harness';
import { accountOf, useAccounts } from './accounts';
import { useUi } from './ui';

const toasts = () => useUi.getState().toasts.map((toast) => toast.message);

const alice = () => account('alice@gmail.com');
const bob = () => account('bob.work@gmail.com');
const needsLogin = () => account('dave@gmail.com', { quota: { state: 'auth_failed' } });
const alsoNeedsLogin = () => account('frank@gmail.com', { quota: { state: 'auth_failed' } });
const unreachable = () => account('erin@gmail.com', { quota: { state: 'timeout' } });

/** Starts the simulated backend with these accounts and has the store read them. */
async function startWith(accounts: Account[]) {
  const bridge = installBridge({ snapshot: { slot_email: null, accounts } });
  await useAccounts.getState().load();
  return bridge;
}

const refreshEnds = (code = 0) => {
  useAccounts.getState().handleRefresh({ event: 'exit', code });
};

beforeEach(() => {
  vi.useFakeTimers();
  resetApp();
});

afterEach(() => {
  vi.useRealTimers();
});

describe('refreshing one account', () => {
  it('keeps naming the account while the refresh goes on', async () => {
    await startWith([alice(), bob()]);

    await useAccounts.getState().refreshQuota(true, 'alice@gmail.com');
    useAccounts
      .getState()
      .handleRefresh({ event: 'progress', position: 1, total: 1, email: 'alice@gmail.com' });

    expect(useAccounts.getState().refresh).toEqual({
      position: 1,
      total: 1,
      targetEmail: 'alice@gmail.com',
    });
  });

  it('says it refreshed that account, not all of them', async () => {
    await startWith([alice(), bob()]);

    await useAccounts.getState().refreshQuota(true, 'alice@gmail.com');
    refreshEnds();

    await vi.waitFor(() => {
      expect(toasts()).toEqual(['已刷新 alice 的额度']);
    });
  });

  it('leaves the accounts that were not asked out of what it says', async () => {
    await startWith([alice(), needsLogin(), unreachable()]);

    await useAccounts.getState().refreshQuota(true, 'alice@gmail.com');
    refreshEnds();

    await vi.waitFor(() => {
      expect(toasts()).toEqual(['已刷新 alice 的额度']);
    });
  });

  it('asks for a new sign-in of the account itself, not of the others that need one', async () => {
    await startWith([alice(), needsLogin(), alsoNeedsLogin(), unreachable()]);

    await useAccounts.getState().refreshQuota(true, 'dave@gmail.com');
    refreshEnds();

    await vi.waitFor(() => {
      expect(toasts()).toEqual(['账号登录已失效（dave），请到账号管理重新登录']);
    });
  });

  it('says the account could not be read when the network or proxy failed for it', async () => {
    await startWith([alice(), needsLogin(), unreachable()]);

    await useAccounts.getState().refreshQuota(true, 'erin@gmail.com');
    refreshEnds();

    await vi.waitFor(() => {
      expect(toasts()).toEqual(['erin 的额度刷新失败，请检查网络或代理']);
    });
  });

  it('says the refresh did not succeed when the core failed, however the account looks', async () => {
    await startWith([alice(), bob()]);

    await useAccounts.getState().refreshQuota(true, 'alice@gmail.com');
    refreshEnds(1);

    await vi.waitFor(() => {
      expect(toasts()).toEqual(['刷新额度没有成功，请检查网络后重试']);
    });
  });

  it('says nothing about an account that was removed in the meantime', async () => {
    const bridge = await startWith([alice(), bob()]);
    await useAccounts.getState().refreshQuota(true, 'alice@gmail.com');
    await bridge.removeAccount('alice@gmail.com');

    refreshEnds();

    await vi.waitFor(() => {
      expect(accountOf(useAccounts.getState().snapshot, 'alice@gmail.com')).toBeUndefined();
    });
    await vi.advanceTimersByTimeAsync(0);
    expect(toasts()).toEqual([]);
  });

  it('tells the check that waited behind a full refresh apart from that full refresh', async () => {
    await startWith([alice(), bob()]);
    await useAccounts.getState().refreshQuota(true);
    await useAccounts.getState().verifyAccount('bob.work@gmail.com');

    refreshEnds();
    refreshEnds();

    await vi.waitFor(() => {
      expect(toasts()).toEqual(['已刷新全部账号额度', '已刷新 bob.work 的额度']);
    });
  });
});
