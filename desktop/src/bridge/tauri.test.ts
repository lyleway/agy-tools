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
