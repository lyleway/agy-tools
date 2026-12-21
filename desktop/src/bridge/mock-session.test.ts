import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { SessionStatus } from '../domain/types';
import { createMockBridge } from './mock';

const REQUEST = {
  account: 'a@gmail.com',
  model: '',
  cwd: '/Users/me/demo',
  resume: '',
  proxy: '',
  cols: 80,
  rows: 24,
};

beforeEach(() => {
  vi.useFakeTimers();
});

afterEach(() => {
  vi.useRealTimers();
});

async function openSession() {
  const bridge = createMockBridge();
  const seen: SessionStatus[] = [];
  bridge.onSessionStatus((_, status) => seen.push(status));
  const id = await bridge.createSession(REQUEST, () => undefined);
  await vi.advanceTimersByTimeAsync(1000);
  const last = () => seen.at(-1);
  const say = async (text: string) => {
    bridge.writeSession(id, `${text}\r`);
    await vi.advanceTimersByTimeAsync(300);
  };
  return { last, say };
}

describe('the context of a simulated session', () => {
  it('is unknown before the first message', async () => {
    const { last } = await openSession();
    expect(last()).toMatchObject({ state: 'running' });
    expect(last()?.context).toBeUndefined();
  });

  it('grows with each message, up to and past the length agy compacts at', async () => {
    const { last, say } = await openSession();
    const used: number[] = [];
    for (const message of ['one', 'two', 'three', 'four', 'five', 'six']) {
      await say(message);
      used.push(last()?.context?.used ?? 0);
    }
    expect(used).toEqual([96_000, 192_000, 288_000, 384_000, 480_000, 576_000]);
    expect(last()?.context).toEqual({ used: 576_000, compacts_at: 512_000, window: 1_048_576 });
  });

  it('does not grow for an empty line', async () => {
    const { last, say } = await openSession();
    await say('');
    expect(last()?.context).toBeUndefined();
  });

  it('is gone once the session is no longer running', async () => {
    const { last, say } = await openSession();
    await say('hello');
    expect(last()?.context).toBeDefined();
    await say('/exhaust');
    expect(last()).toMatchObject({ state: 'exhausted' });
    expect(last()?.context).toBeUndefined();
  });
});
