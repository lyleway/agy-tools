import { beforeEach, describe, expect, it, vi } from 'vitest';
import { installBridge, resetApp } from '../test/harness';
import { accountOf, useAccounts } from './accounts';
import { useUi } from './ui';

const snapshot = () => useAccounts.getState().snapshot;
const toasts = () => useUi.getState().toasts.map((toast) => toast.message);

beforeEach(() => {
  resetApp();
});

describe('setRotationGroup', () => {
  it('shows the group the backend settled on, and keeps it', async () => {
    const bridge = installBridge();
    await useAccounts.getState().load();

    // A name spelled like an existing group joins it, and the account shows the group's spelling.
    const saved = await useAccounts.getState().setRotationGroup('carol@gmail.com', '  pro ');

    expect(saved).toBe(true);
    expect(accountOf(snapshot(), 'carol@gmail.com')?.rotation_group).toBe('Pro');
    expect(accountOf(await bridge.accounts(), 'carol@gmail.com')?.rotation_group).toBe('Pro');
  });

  it('takes the account out of its group when the name is empty', async () => {
    const bridge = installBridge();
    await useAccounts.getState().load();

    await useAccounts.getState().setRotationGroup('alice@gmail.com', '');

    expect(accountOf(snapshot(), 'alice@gmail.com')?.rotation_group).toBeNull();
    expect(accountOf(await bridge.accounts(), 'alice@gmail.com')?.rotation_group).toBeNull();
  });

  it('says so and leaves the account as it was when the name is refused', async () => {
    const bridge = installBridge();
    await useAccounts.getState().load();
    vi.spyOn(bridge, 'setRotationGroup').mockRejectedValueOnce(new Error('没能保存'));

    const saved = await useAccounts.getState().setRotationGroup('alice@gmail.com', 'Team');

    expect(saved).toBe(false);
    expect(accountOf(snapshot(), 'alice@gmail.com')?.rotation_group).toBe('Pro');
    expect(toasts()).toEqual(['没能保存']);
  });
});

describe('setWeight', () => {
  it('shows the weight the backend kept, and keeps it', async () => {
    const bridge = installBridge();
    await useAccounts.getState().load();

    const saved = await useAccounts.getState().setWeight('carol@gmail.com', 80);

    expect(saved).toBe(true);
    expect(accountOf(snapshot(), 'carol@gmail.com')?.weight).toBe(80);
    expect(accountOf(await bridge.accounts(), 'carol@gmail.com')?.weight).toBe(80);
    expect(accountOf(snapshot(), 'alice@gmail.com')?.weight).toBe(50);
  });

  it('says why and leaves the account as it was when the number is refused', async () => {
    installBridge();
    await useAccounts.getState().load();
    await useAccounts.getState().setWeight('carol@gmail.com', 80);

    const saved = await useAccounts.getState().setWeight('carol@gmail.com', 101);

    expect(saved).toBe(false);
    expect(accountOf(snapshot(), 'carol@gmail.com')?.weight).toBe(80);
    expect(toasts()).toEqual(['权重要在 1 到 100 之间；不想让账号参与自动换号，请把它移出轮换分组']);
  });
});

describe('setAlias', () => {
  it('shows the alias the backend kept, and takes it away when empty', async () => {
    installBridge();
    await useAccounts.getState().load();

    expect(await useAccounts.getState().setAlias('carol@gmail.com', 'lab')).toBe(true);
    expect(accountOf(snapshot(), 'carol@gmail.com')?.alias).toBe('lab');

    expect(await useAccounts.getState().setAlias('carol@gmail.com', '')).toBe(true);
    expect(accountOf(snapshot(), 'carol@gmail.com')?.alias).toBe('');
  });

  it('says whose it is, and leaves the account as it was when another account has the alias', async () => {
    installBridge();
    await useAccounts.getState().load();
    await useAccounts.getState().setAlias('alice@gmail.com', 'work');

    const saved = await useAccounts.getState().setAlias('carol@gmail.com', 'work');

    expect(saved).toBe(false);
    expect(accountOf(snapshot(), 'carol@gmail.com')?.alias).toBe('');
    expect(toasts()).toEqual(['别名「work」已经是 alice@gmail.com 的了，请换一个']);
  });
});
