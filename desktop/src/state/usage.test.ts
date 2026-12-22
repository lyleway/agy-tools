import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { reportsOf } from '../test/usageFactory';
import { installBridge, resetApp } from '../test/harness';
import { useUsage } from './usage';

beforeEach(() => {
  resetApp();
  vi.useFakeTimers({ toFake: ['Date'] });
  vi.setSystemTime(new Date('2026-12-18T11:10:00'));
});

afterEach(() => {
  vi.useRealTimers();
});

describe('reading the usage', () => {
  it('keeps the reports and when they were read', async () => {
    const reports = reportsOf({ usage: { requests: 7 } });
    installBridge({ usage: reports });

    await useUsage.getState().load();

    expect(useUsage.getState()).toMatchObject({
      reports,
      readAt: new Date('2026-12-18T11:10:00').getTime(),
      failure: '',
      loading: false,
    });
  });

  it('shows the last reports while the next reading is under way', async () => {
    const first = reportsOf({ usage: { requests: 7 } });
    const bridge = installBridge({ usage: first });
    await useUsage.getState().load();

    let finish: (reports: ReturnType<typeof reportsOf>) => void = () => undefined;
    vi.spyOn(bridge, 'usage').mockReturnValue(
      new Promise((resolve) => {
        finish = resolve;
      }),
    );
    const reading = useUsage.getState().load();

    expect(useUsage.getState()).toMatchObject({ reports: first, loading: true });
    const second = reportsOf({ usage: { requests: 9 } });
    finish(second);
    await reading;
    expect(useUsage.getState()).toMatchObject({ reports: second, loading: false });
  });

  it('does not start a second reading while one is under way', async () => {
    const bridge = installBridge({ usage: reportsOf() });
    const asked = vi.spyOn(bridge, 'usage');

    await Promise.all([useUsage.getState().load(), useUsage.getState().load()]);

    expect(asked).toHaveBeenCalledTimes(1);
  });

  it('keeps the old reports and says why when a reading fails', async () => {
    const reports = reportsOf({ usage: { requests: 7 } });
    const bridge = installBridge({ usage: reports });
    await useUsage.getState().load();
    vi.spyOn(bridge, 'usage').mockRejectedValue(new Error('读取用量超时，请稍后再试'));
    vi.setSystemTime(new Date('2026-12-18T12:00:00'));

    await useUsage.getState().load();

    expect(useUsage.getState()).toMatchObject({
      reports,
      readAt: new Date('2026-12-18T11:10:00').getTime(),
      failure: '读取用量超时，请稍后再试',
      loading: false,
    });
  });

  it('can read again after a failure, and forgets the failure when it works', async () => {
    const bridge = installBridge({ usage: reportsOf() });
    vi.spyOn(bridge, 'usage').mockRejectedValueOnce(new Error('没读成'));
    await useUsage.getState().load();
    expect(useUsage.getState()).toMatchObject({ reports: null, failure: '没读成' });

    await useUsage.getState().load();

    expect(useUsage.getState()).toMatchObject({ failure: '', loading: false });
    expect(useUsage.getState().reports).not.toBeNull();
  });
});

describe('choosing the period', () => {
  it('starts on a week and keeps what was chosen, with no new reading', () => {
    const bridge = installBridge({ usage: reportsOf() });
    const asked = vi.spyOn(bridge, 'usage');
    expect(useUsage.getState().period).toBe('7d');

    useUsage.getState().choosePeriod('30d');

    expect(useUsage.getState().period).toBe('30d');
    expect(asked).not.toHaveBeenCalled();
  });
});
