import { beforeEach, describe, expect, it, vi } from 'vitest';
import { tauriBridge } from './tauri';

const invoke = vi.hoisted(() => vi.fn());

vi.mock('@tauri-apps/api/core', () => ({
  invoke,
  Channel: class {
    onmessage: (message: unknown) => void = () => undefined;
  },
}));

beforeEach(() => {
  invoke.mockReset();
});

describe('clipboard', () => {
  it('reads rich clipboard content and writes text through the backend', async () => {
    invoke.mockResolvedValueOnce({ kind: 'media' });
    await expect(tauriBridge.clipboardRead()).resolves.toEqual({ kind: 'media' });
    expect(invoke).toHaveBeenCalledExactlyOnceWith('clipboard_read', undefined);

    invoke.mockReset();
    invoke.mockResolvedValueOnce(undefined);
    await expect(tauriBridge.clipboardWrite('hello')).resolves.toBeUndefined();
    expect(invoke).toHaveBeenCalledExactlyOnceWith('clipboard_write', { text: 'hello' });
  });
});

describe('requestQuit', () => {
  it('hands quitting to the main window through the backend', async () => {
    invoke.mockResolvedValue(undefined);

    await expect(tauriBridge.requestQuit()).resolves.toBeUndefined();

    expect(invoke).toHaveBeenCalledExactlyOnceWith('request_quit', undefined);
  });
});

describe('switchApp', () => {
  it('asks the backend, saying whether the user agreed to quit the app, and gives the outcome', async () => {
    invoke.mockResolvedValue({ status: 'reopened' });

    await expect(tauriBridge.switchApp('a@gmail.com', true)).resolves.toBe('reopened');

    expect(invoke).toHaveBeenCalledExactlyOnceWith('switch_app', {
      email: 'a@gmail.com',
      quitRunning: true,
    });
  });

  it('never claims the user agreed when they did not', async () => {
    invoke.mockResolvedValue({ status: 'needs_quit' });

    await expect(tauriBridge.switchApp('a@gmail.com', false)).resolves.toBe('needs_quit');

    expect(invoke).toHaveBeenCalledExactlyOnceWith('switch_app', {
      email: 'a@gmail.com',
      quitRunning: false,
    });
  });

  it('passes on the sentence the backend gave when it refuses', async () => {
    const refusal = 'Antigravity 没有退出，账号没有改动，请自己退出 Antigravity 后再试';
    invoke.mockRejectedValue(refusal);

    await expect(tauriBridge.switchApp('a@gmail.com', true)).rejects.toThrow(refusal);
  });
});

describe('setRotationGroup', () => {
  it('sends the account and the group as typed, and gives back the group the core stored', async () => {
    invoke.mockResolvedValue({ group: 'Pro' });

    await expect(tauriBridge.setRotationGroup('a@gmail.com', ' pro ')).resolves.toBe('Pro');

    expect(invoke).toHaveBeenCalledExactlyOnceWith('set_rotation_group', {
      email: 'a@gmail.com',
      group: ' pro ',
    });
  });

  it('gives back nothing when the account was taken out of rotation', async () => {
    invoke.mockResolvedValue({ group: null });

    await expect(tauriBridge.setRotationGroup('a@gmail.com', '')).resolves.toBeNull();
  });

  it('passes on the sentence the core gave when it refuses the name', async () => {
    const refusal = '分组名最多 24 个字，且不能含有特殊字符';
    invoke.mockRejectedValue(refusal);

    await expect(tauriBridge.setRotationGroup('a@gmail.com', 'x'.repeat(25))).rejects.toThrow(refusal);
  });
});

describe('setWeight', () => {
  it('sends the account and the number, and gives back the weight the core keeps', async () => {
    invoke.mockResolvedValue({ weight: 70 });

    await expect(tauriBridge.setWeight('a@gmail.com', 70)).resolves.toBe(70);

    expect(invoke).toHaveBeenCalledExactlyOnceWith('set_weight', { email: 'a@gmail.com', weight: 70 });
  });

  it('passes on the sentence the core gave when it refuses the number', async () => {
    const refusal = '权重要在 1 到 100 之间；不想让账号参与自动换号，请把它移出轮换分组';
    invoke.mockRejectedValue(refusal);

    await expect(tauriBridge.setWeight('a@gmail.com', 101)).rejects.toThrow(refusal);
  });
});

describe('setAlias', () => {
  it('sends the alias as typed, and gives back the one the core keeps', async () => {
    invoke.mockResolvedValue({ alias: 'work' });

    await expect(tauriBridge.setAlias('a@gmail.com', 'work')).resolves.toBe('work');

    expect(invoke).toHaveBeenCalledExactlyOnceWith('set_alias', { email: 'a@gmail.com', alias: 'work' });
  });

  it('takes the alias away with an empty one', async () => {
    invoke.mockResolvedValue({ alias: '' });

    await expect(tauriBridge.setAlias('a@gmail.com', '')).resolves.toBe('');

    expect(invoke).toHaveBeenCalledExactlyOnceWith('set_alias', { email: 'a@gmail.com', alias: '' });
  });

  it('passes on the sentence the core gave when the name is taken', async () => {
    const refusal = '别名「work」已经是 b@gmail.com 的了，请换一个';
    invoke.mockRejectedValue(refusal);

    await expect(tauriBridge.setAlias('a@gmail.com', 'work')).rejects.toThrow(refusal);
  });
});

describe('setSubscription', () => {
  const details = {
    plan: 'Google AI Pro (5 TB)',
    price: '¥720',
    period: 'month' as const,
    next_payment: '2027-01-08',
    payment_card: '招行 Visa 尾号 1234',
  };

  it('sends every field as typed and returns what the core kept', async () => {
    invoke.mockResolvedValue({ subscription: details });

    await expect(tauriBridge.setSubscription('a@gmail.com', details)).resolves.toEqual(details);

    expect(invoke).toHaveBeenCalledExactlyOnceWith('set_subscription', {
      email: 'a@gmail.com',
      plan: details.plan,
      price: details.price,
      period: details.period,
      nextPayment: details.next_payment,
      paymentCard: details.payment_card,
    });
  });

  it('resolves with null when every field was empty and the details were removed', async () => {
    invoke.mockResolvedValue({ subscription: null });

    await expect(
      tauriBridge.setSubscription('a@gmail.com', {
        plan: '',
        price: '',
        period: '',
        next_payment: '',
        payment_card: '',
      }),
    ).resolves.toBeNull();

    expect(invoke).toHaveBeenCalledExactlyOnceWith('set_subscription', {
      email: 'a@gmail.com',
      plan: '',
      price: '',
      period: '',
      nextPayment: '',
      paymentCard: '',
    });
  });

  it('passes on the sentence the core gave when it refuses a field', async () => {
    const refusal = '支付卡只写名称或尾号（如「招商银行 Visa 尾号 1234」），不要填完整卡号或安全码';
    invoke.mockRejectedValue(refusal);

    await expect(
      tauriBridge.setSubscription('a@gmail.com', { ...details, payment_card: '4111111111111111' }),
    ).rejects.toThrow(refusal);
  });
});

describe('the Antigravity app switching by itself', () => {
  it('sends the group as typed and gives back the one the core chose', async () => {
    invoke.mockResolvedValue({ group: 'Pro' });

    await expect(tauriBridge.setAppAutoGroup(' pro ')).resolves.toBe('Pro');

    expect(invoke).toHaveBeenCalledExactlyOnceWith('set_app_auto_group', { group: ' pro ' });
  });

  it('gives back nothing once it is turned off', async () => {
    invoke.mockResolvedValue({ group: null });

    await expect(tauriBridge.setAppAutoGroup('')).resolves.toBeNull();
  });

  it('starts and stops the task that does it', async () => {
    invoke.mockResolvedValue(undefined);

    await tauriBridge.startAppAuto();
    await tauriBridge.stopAppAuto();

    expect(invoke.mock.calls).toEqual([['start_app_auto', undefined], ['stop_app_auto', undefined]]);
  });

  it('passes on the sentence the core gave when it refuses the group', async () => {
    const refusal = '没有名为「Nope」的分组';
    invoke.mockRejectedValue(refusal);

    await expect(tauriBridge.setAppAutoGroup('Nope')).rejects.toThrow(refusal);
  });
});

describe('conversationModel', () => {
  it('asks the core for the conversation model and gives back the id', async () => {
    invoke.mockResolvedValue({ model: 'claude-sonnet-5-5-high' });

    await expect(tauriBridge.conversationModel('conv-1')).resolves.toBe('claude-sonnet-5-5-high');

    expect(invoke).toHaveBeenCalledExactlyOnceWith('conversation_model', { id: 'conv-1' });
  });
});

describe('agyVersion', () => {
  it('asks without arguments and gives back the report as the core spelled it', async () => {
    const report = {
      agy_installed: true,
      installed_version: '1.5.25',
      latest_version: '1.5.26',
      auto_update_enabled: false,
      update_available: true,
    };
    invoke.mockResolvedValue(report);

    await expect(tauriBridge.agyVersion()).resolves.toEqual(report);

    expect(invoke).toHaveBeenCalledExactlyOnceWith('agy_version', undefined);
  });

  it('passes on the sentence the backend gave when the check itself fails', async () => {
    invoke.mockRejectedValue('找不到 Agy 核心组件，请重新安装应用');

    await expect(tauriBridge.agyVersion()).rejects.toThrow('找不到 Agy 核心组件，请重新安装应用');
  });
});

describe('the terminal commands', () => {
  const status = {
    supported: true,
    commands: { 'agy-auto': 'linked', 'agy-core': 'linked' },
    agy: 'wrapped',
    shell: 'zsh',
    rc_file: '/Users/me/.zshrc',
    command_dir: '/Users/me/.local/bin',
    on_path: true,
  };

  it('reads, sets up and takes away the setup, each time giving back what is set up now', async () => {
    invoke.mockResolvedValue(status);

    await expect(tauriBridge.terminalStatus()).resolves.toEqual(status);
    await expect(tauriBridge.terminalInstall()).resolves.toEqual(status);
    await expect(tauriBridge.terminalUninstall()).resolves.toEqual(status);

    expect(invoke.mock.calls).toEqual([
      ['terminal_status', undefined],
      ['terminal_install', undefined],
      ['terminal_uninstall', undefined],
    ]);
  });

  it('says plainly where there is nothing to set up', async () => {
    invoke.mockResolvedValue({ supported: false });

    await expect(tauriBridge.terminalStatus()).resolves.toEqual({ supported: false });
  });

  it('passes on the sentence the core gave when it cannot write the files', async () => {
    const refusal = '没能写入终端命令，请确认磁盘与目录可以写入后再试';
    invoke.mockRejectedValue(refusal);

    await expect(tauriBridge.terminalInstall()).rejects.toThrow(refusal);
  });
});

describe('the network proxy', () => {
  const status = {
    mode: 'manual',
    url: 'http://127.0.0.1:7890',
    bypass: ['.local'],
    effective: { url: 'http://127.0.0.1:7890', source: 'saved', reachable: true },
  };

  it('reads how it stands', async () => {
    invoke.mockResolvedValue(status);

    await expect(tauriBridge.proxyStatus()).resolves.toEqual(status);

    expect(invoke).toHaveBeenCalledExactlyOnceWith('proxy_status', undefined);
  });

  it('chooses a way, with the address that matters to the manual one, and gives back how it stands', async () => {
    invoke.mockResolvedValue(status);

    await expect(tauriBridge.proxySet('manual', 'http://127.0.0.1:7890')).resolves.toEqual(status);
    await tauriBridge.proxySet('auto', '');

    expect(invoke.mock.calls).toEqual([
      ['proxy_set', { mode: 'manual', url: 'http://127.0.0.1:7890' }],
      ['proxy_set', { mode: 'auto', url: '' }],
    ]);
  });

  it('replaces the hosts that skip it', async () => {
    invoke.mockResolvedValue({ ...status, bypass: ['.corp.com'] });

    await expect(tauriBridge.proxyBypass(['.corp.com'])).resolves.toMatchObject({ bypass: ['.corp.com'] });

    expect(invoke).toHaveBeenCalledExactlyOnceWith('proxy_bypass', { hosts: ['.corp.com'] });
  });

  it('passes on the sentence the core gave when it refuses an address', async () => {
    const refusal = '代理端口必须是 1 到 65535 之间的数字';
    invoke.mockRejectedValue(refusal);

    await expect(tauriBridge.proxySet('manual', '127.0.0.1:0')).rejects.toThrow(refusal);
  });
});

describe('what sessions show', () => {
  it('reads both switches at once', async () => {
    invoke.mockResolvedValue({ hud: true, title: false });

    await expect(tauriBridge.displaySettings()).resolves.toEqual({ hud: true, title: false });

    expect(invoke).toHaveBeenCalledExactlyOnceWith('display_settings', undefined);
  });

  it('switches one and gives back whether it is on now', async () => {
    invoke.mockResolvedValue({ enabled: false });

    await expect(tauriBridge.setDisplay('hud', false)).resolves.toBe(false);

    expect(invoke).toHaveBeenCalledExactlyOnceWith('set_display', { item: 'hud', enabled: false });
  });
});

describe('the auto-compaction threshold', () => {
  it('reads the chosen mode', async () => {
    invoke.mockResolvedValue({ mode: 'recommended' });

    await expect(tauriBridge.compactionSettings()).resolves.toBe('recommended');

    expect(invoke).toHaveBeenCalledExactlyOnceWith('compaction_settings', undefined);
  });

  it('sets it and returns the mode the core kept', async () => {
    invoke.mockResolvedValue({ mode: 'default' });

    await expect(tauriBridge.setCompaction('default')).resolves.toBe('default');

    expect(invoke).toHaveBeenCalledExactlyOnceWith('set_compaction', { mode: 'default' });
  });
});

describe('moving from agy-bar', () => {
  const plan = { found: true, applied: false, record: '', undoable: '', accounts: [] };

  it('previews, saying whether only the accounts are to move', async () => {
    invoke.mockResolvedValue(plan);

    await expect(tauriBridge.migrationPreview(true)).resolves.toEqual(plan);
    await tauriBridge.migrationPreview(false);

    expect(invoke.mock.calls).toEqual([
      ['migration_preview', { accountsOnly: true }],
      ['migration_preview', { accountsOnly: false }],
    ]);
  });

  it('moves, saying the same, and gives back the plan as it was carried out', async () => {
    invoke.mockResolvedValue({ ...plan, applied: true, record: '20261219-120000' });

    await expect(tauriBridge.migrationApply(false)).resolves.toMatchObject({
      applied: true,
      record: '20261219-120000',
    });

    expect(invoke).toHaveBeenCalledExactlyOnceWith('migration_apply', { accountsOnly: false });
  });

  it('undoes, and gives back what was restored', async () => {
    const undone = { restored: 9, kept: [], logins_removed: 2, logins_kept: 0 };
    invoke.mockResolvedValue(undone);

    await expect(tauriBridge.migrationRollback()).resolves.toEqual(undone);

    expect(invoke).toHaveBeenCalledExactlyOnceWith('migration_rollback', undefined);
  });

  it('passes on the sentence the core gave when the move fails', async () => {
    invoke.mockRejectedValue('迁移到一半没能写入文件');

    await expect(tauriBridge.migrationApply(false)).rejects.toThrow('迁移到一半没能写入文件');
  });
});
