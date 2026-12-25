import { describe, expect, it } from 'vitest';
import { EMPTY_SUBSCRIPTION } from '../domain/subscription';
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

describe('the simulated subscription details', () => {
  it('are kept once filled in, trimmed, and removed when every field is empty', async () => {
    const bridge = createMockBridge();
    expect((await accountOf(bridge, 'alice@gmail.com'))?.subscription).toBeUndefined();

    await expect(
      bridge.setSubscription('alice@gmail.com', {
        plan: ' Google AI Pro (5 TB) ',
        price: ' ¥720 ',
        period: 'month',
        next_payment: ' 2027-01-08 ',
        payment_card: ' 招行 Visa 尾号 1234 ',
      }),
    ).resolves.toEqual({
      plan: 'Google AI Pro (5 TB)',
      price: '¥720',
      period: 'month',
      next_payment: '2027-01-08',
      payment_card: '招行 Visa 尾号 1234',
    });
    expect((await accountOf(bridge, 'alice@gmail.com'))?.subscription?.plan).toBe(
      'Google AI Pro (5 TB)',
    );

    await expect(
      bridge.setSubscription('alice@gmail.com', { ...EMPTY_SUBSCRIPTION, plan: '   ' }),
    ).resolves.toBeNull();
    expect((await accountOf(bridge, 'alice@gmail.com'))?.subscription).toBeUndefined();
  });

  it('are refused with the core’s reasons and change nothing', async () => {
    const bridge = createMockBridge();
    const start = {
      plan: 'Pro',
      price: '¥720',
      period: 'month' as const,
      next_payment: '2027-01-08',
      payment_card: 'xx',
    };
    await bridge.setSubscription('alice@gmail.com', start);
    const cases = [
      [{ plan: 'x'.repeat(81) }, '订阅套餐最多 80 个字'],
      [{ plan: 'Pro\nUltra' }, '订阅套餐不能包含换行等控制字符'],
      [{ period: 'week' as 'month' }, '付款周期只能选按月或按年'],
      [{ next_payment: '2027-02-30' }, '下次付款日期不是有效的日期'],
      [{ payment_card: '4111111111111111' }, '不要填完整卡号或安全码'],
    ] as const;
    for (const [changes, message] of cases) {
      await expect(
        bridge.setSubscription('alice@gmail.com', { ...start, ...changes }),
        JSON.stringify(changes),
      ).rejects.toThrow(message);
    }
    expect((await accountOf(bridge, 'alice@gmail.com'))?.subscription).toEqual(start);
  });
});
