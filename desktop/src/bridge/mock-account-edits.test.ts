import { describe, expect, it } from 'vitest';
import { createMockBridge } from './mock';

const accountOf = async (bridge: ReturnType<typeof createMockBridge>, email: string) =>
  (await bridge.accounts()).accounts.find((item) => item.email === email);

describe('the simulated rotation group', () => {
  it('collapses spaces, joins a group spelled the same ignoring case, and lets an account out', async () => {
    const bridge = createMockBridge();

    await expect(bridge.setRotationGroup('carol@gmail.com', '  pro ')).resolves.toBe('Pro');
    await expect(bridge.setRotationGroup('carol@gmail.com', 'My   Team')).resolves.toBe('My Team');
    await expect(bridge.setRotationGroup('carol@gmail.com', '')).resolves.toBeNull();

    expect((await accountOf(bridge, 'carol@gmail.com'))?.rotation_group).toBeNull();
  });

  it('refuses a name that is too long, and changes nothing', async () => {
    const bridge = createMockBridge();
    await bridge.setRotationGroup('carol@gmail.com', 'Team');

    await expect(bridge.setRotationGroup('carol@gmail.com', 'x'.repeat(25))).rejects.toThrow('分组名最多 24 个字');

    expect((await accountOf(bridge, 'carol@gmail.com'))?.rotation_group).toBe('Team');
  });
});

describe('the simulated weight', () => {
  it('is the default one until another is given, and is kept once given', async () => {
    const bridge = createMockBridge();
    expect((await accountOf(bridge, 'alice@gmail.com'))?.weight).toBe(50);

    await expect(bridge.setWeight('alice@gmail.com', 80)).resolves.toBe(80);

    expect((await accountOf(bridge, 'alice@gmail.com'))?.weight).toBe(80);
    expect((await accountOf(bridge, 'bob.work@gmail.com'))?.weight).toBe(50);
  });

  it('is refused outside 1 to 100 or when it is no whole number, with the core’s sentence', async () => {
    const bridge = createMockBridge();
    await bridge.setWeight('alice@gmail.com', 80);

    for (const weight of [0, 101, -3, 5.5]) {
      await expect(bridge.setWeight('alice@gmail.com', weight), String(weight)).rejects.toThrow(
        '权重要在 1 到 100 之间',
      );
    }

    expect((await accountOf(bridge, 'alice@gmail.com'))?.weight).toBe(80);
  });
});

describe('the simulated alias', () => {
  it('is kept once given, and taken away by an empty one', async () => {
    const bridge = createMockBridge();
    expect((await accountOf(bridge, 'alice@gmail.com'))?.alias).toBe('');

    await expect(bridge.setAlias('alice@gmail.com', 'work')).resolves.toBe('work');
    expect((await accountOf(bridge, 'alice@gmail.com'))?.alias).toBe('work');

    await expect(bridge.setAlias('alice@gmail.com', '')).resolves.toBe('');
    expect((await accountOf(bridge, 'alice@gmail.com'))?.alias).toBe('');
  });

  it('is refused when it has the wrong shape, with the core’s sentence', async () => {
    const bridge = createMockBridge();
    await bridge.setAlias('alice@gmail.com', 'work');

    for (const alias of ['12', 'my work', '-work', 'x'.repeat(33)]) {
      await expect(bridge.setAlias('alice@gmail.com', alias), alias).rejects.toThrow('别名只能用');
    }

    expect((await accountOf(bridge, 'alice@gmail.com'))?.alias).toBe('work');
  });

  it('is refused when another account has it, whatever the letter case, and says whose it is', async () => {
    const bridge = createMockBridge();
    await bridge.setAlias('alice@gmail.com', 'work');

    await expect(bridge.setAlias('bob.work@gmail.com', 'WORK')).rejects.toThrow('alice@gmail.com');
    // The account itself may spell its own alias another way.
    await expect(bridge.setAlias('alice@gmail.com', 'Work')).resolves.toBe('Work');
  });
});
