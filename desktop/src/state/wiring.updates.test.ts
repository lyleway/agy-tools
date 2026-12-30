import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { CURRENT_VERSION } from '../domain/updateCheck';
import { installBridge, resetApp } from '../test/harness';
import { useUi } from './ui';
import { checkForUpdate, checkForUpdateNow, startUpdateTimer } from './wiring';

const toasts = () => useUi.getState().toasts.map((toast) => toast.message);

beforeEach(() => {
  vi.useFakeTimers();
  resetApp();
});

afterEach(() => {
  vi.useRealTimers();
});

describe('update checks', () => {
  it('stores available update once, ignores dismissed version, and re-checks on focus cooldown and interval', async () => {
    const release = {
      version: '1.0.2',
      url: 'https://github.com/lyleway/agy-tools/releases/tag/v1.0.2',
      download_url: 'https://github.com/lyleway/agy-tools/releases/download/v1.0.2/app.tar.gz',
      sha256: '0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef',
    };
    const bridge = installBridge({ update: release });
    const check = vi.spyOn(bridge, 'checkUpdate');
    useUi.getState().setBoot({ phase: 'ready' });
    const stop = startUpdateTimer(bridge);

    await checkForUpdate(bridge);
    expect(useUi.getState().updateState).toEqual({ kind: 'available', update: release });

    // Dismissing hides this version across subsequent periodic checks.
    useUi.getState().dismissUpdate();
    expect(useUi.getState().updateState).toBeNull();
    await checkForUpdate(bridge);
    expect(useUi.getState().updateState).toBeNull();

    // Focus before cooldown does not re-probe; focus after 30 minutes does.
    window.dispatchEvent(new Event('focus'));
    expect(check).toHaveBeenCalledTimes(2);
    await vi.advanceTimersByTimeAsync(31 * 60_000);
    window.dispatchEvent(new Event('focus'));
    expect(check).toHaveBeenCalledTimes(3);

    // 6-hour interval also checks when a newer version is published.
    check.mockResolvedValueOnce({ ...release, version: '1.0.3' });
    await vi.advanceTimersByTimeAsync(6 * 3_600_000);
    expect(useUi.getState().updateState).toEqual({
      kind: 'available',
      update: { ...release, version: '1.0.3' },
    });

    stop();
  });

  it('retries a failed check on the next focus soon, not after the full cooldown', async () => {
    const bridge = installBridge();
    const check = vi.spyOn(bridge, 'checkUpdate').mockRejectedValueOnce(new Error('rate limited'));
    useUi.getState().setBoot({ phase: 'ready' });
    const stop = startUpdateTimer(bridge);

    window.dispatchEvent(new Event('focus'));
    expect(check).not.toHaveBeenCalled();

    // The first attempt fails (rate limited); an answered retry is due a minute later.
    await vi.advanceTimersByTimeAsync(61_000);
    window.dispatchEvent(new Event('focus'));
    expect(check).toHaveBeenCalledTimes(1);

    await vi.advanceTimersByTimeAsync(61_000);
    window.dispatchEvent(new Event('focus'));
    expect(check).toHaveBeenCalledTimes(2);

    // The retry answered, so the full focus cooldown applies again.
    await vi.advanceTimersByTimeAsync(29 * 60_000);
    window.dispatchEvent(new Event('focus'));
    expect(check).toHaveBeenCalledTimes(2);

    await vi.advanceTimersByTimeAsync(2 * 60_000);
    window.dispatchEvent(new Event('focus'));
    expect(check).toHaveBeenCalledTimes(3);

    stop();
  });

  it('says the app is up to date when a manual check finds nothing', async () => {
    const bridge = installBridge();

    await checkForUpdateNow(bridge);

    expect(useUi.getState().updateState).toBeNull();
    expect(toasts()).toEqual([`已是最新版本 v${CURRENT_VERSION}`]);
  });

  it('shows a dismissed update again on a manual check', async () => {
    const release = {
      version: '1.0.2',
      url: 'https://github.com/lyleway/agy-tools/releases/tag/v1.0.2',
      download_url: 'https://github.com/lyleway/agy-tools/releases/download/v1.0.2/app.tar.gz',
      sha256: '0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef',
    };
    const bridge = installBridge({ update: release });

    await checkForUpdate(bridge);
    useUi.getState().dismissUpdate();
    expect(useUi.getState().updateState).toBeNull();

    await checkForUpdateNow(bridge);

    expect(useUi.getState().updateState).toEqual({ kind: 'available', update: release });
  });

  it('says why when a manual check fails', async () => {
    const bridge = installBridge();
    vi.spyOn(bridge, 'checkUpdate').mockRejectedValueOnce(
      new Error('检查更新失败，请检查网络或代理设置'),
    );

    await checkForUpdateNow(bridge);

    expect(useUi.getState().updateState).toBeNull();
    expect(toasts()).toEqual(['检查更新失败，请检查网络或代理设置']);
  });
});
