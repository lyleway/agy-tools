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
