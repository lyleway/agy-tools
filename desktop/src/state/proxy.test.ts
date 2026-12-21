import { beforeEach, describe, expect, it, vi } from 'vitest';
import type { ProxyStatus } from '../domain/proxy';
import { installBridge, resetApp } from '../test/harness';
import { loadLaunch } from './prefs';
import { useProxy } from './proxy';

beforeEach(() => {
  resetApp();
});

const proxy = () => useProxy.getState();

describe('reading the proxy setting', () => {
  it('keeps how it stands', async () => {
    installBridge({ proxy: { mode: 'manual', url: 'http://127.0.0.1:7890' } });

    await proxy().load();

    expect(proxy().status).toMatchObject({ mode: 'manual', url: 'http://127.0.0.1:7890' });
    expect(proxy().problem).toBe('');
  });

  it('says why it could not be read, and keeps what it knew', async () => {
    const bridge = installBridge();
    await proxy().load();
    vi.spyOn(bridge, 'proxyStatus').mockRejectedValue(new Error('找不到 Agy 核心组件，请重新安装应用'));

    await proxy().load();

    expect(proxy().problem).toBe('找不到 Agy 核心组件，请重新安装应用');
    expect(proxy().status).toMatchObject({ mode: 'off' });
  });
});

describe('changing the proxy', () => {
  it('chooses the way and keeps the answer', async () => {
    const bridge = installBridge();

    await proxy().apply({ mode: 'manual', url: 'http://127.0.0.1:7890' });

    expect(bridge.controls.proxy()).toMatchObject({ mode: 'manual', url: 'http://127.0.0.1:7890' });
    expect(proxy().status).toMatchObject({ mode: 'manual', effective: { source: 'saved' } });
    expect(proxy().working).toBe(false);
  });

  it('remembers a manual address among the recent proxies', async () => {
    installBridge();

    await proxy().apply({ mode: 'manual', url: 'http://127.0.0.1:7890' });

    expect(loadLaunch().recentProxies).toEqual(['http://127.0.0.1:7890']);
  });

  it('remembers nothing when no address was chosen', async () => {
    installBridge();

    await proxy().apply({ mode: 'auto', url: '' });
    await proxy().apply({ mode: 'off', url: '' });

    expect(loadLaunch().recentProxies).toEqual([]);
  });

  it('replaces the hosts that skip it only when they differ', async () => {
    const bridge = installBridge();
    const bypass = vi.spyOn(bridge, 'proxyBypass');

    await proxy().apply({ mode: 'auto', url: '', bypass: ['.local'] });
    expect(bypass).not.toHaveBeenCalled();

    await proxy().apply({ mode: 'auto', url: '', bypass: ['.corp.com'] });
    expect(bypass).toHaveBeenCalledExactlyOnceWith(['.corp.com']);
    expect(proxy().status?.bypass).toEqual(['.corp.com']);
  });

  it('leaves the hosts alone when none are given', async () => {
    const bridge = installBridge();
    const bypass = vi.spyOn(bridge, 'proxyBypass');

    await proxy().apply({ mode: 'manual', url: 'http://127.0.0.1:7890' });

    expect(bypass).not.toHaveBeenCalled();
  });

  it('rejects with the reason, reads the setting again, and is not busy any more', async () => {
    const bridge = installBridge();
    await proxy().apply({ mode: 'manual', url: 'http://127.0.0.1:7890' });
    vi.spyOn(bridge, 'proxyBypass').mockRejectedValue(new Error('直连名单里的“bad host”写法不对'));

    await expect(
      proxy().apply({ mode: 'off', url: '', bypass: ['bad host'] }),
    ).rejects.toThrow('“bad host”');

    // The first half went through, and the window shows what really is saved.
    expect(proxy().status).toMatchObject({ mode: 'off', url: 'http://127.0.0.1:7890' });
    expect(proxy().working).toBe(false);
  });

  it('is busy while a change is under way', async () => {
    const bridge = installBridge();
    let release: () => void = () => undefined;
    vi.spyOn(bridge, 'proxySet').mockReturnValue(
      new Promise((resolve) => {
        release = () => {
          resolve({ mode: 'auto', url: '', bypass: [], effective: null });
        };
      }),
    );

    const pending = proxy().apply({ mode: 'auto', url: '' });
    expect(proxy().working).toBe(true);
    release();
    await pending;

    expect(proxy().working).toBe(false);
  });
});

describe('a read that is still under way when the proxy is changed', () => {
  it('does not put its older answer over the change', async () => {
    const bridge = installBridge();
    const older: ProxyStatus = { mode: 'off', url: '', bypass: ['.local'], effective: null };
    let answer: (status: ProxyStatus) => void = () => undefined;
    vi.spyOn(bridge, 'proxyStatus').mockReturnValueOnce(
      new Promise((resolve) => {
        answer = resolve;
      }),
    );

    const reading = proxy().load();
    await proxy().apply({ mode: 'auto', url: '' });
    answer(older);
    await reading;

    expect(proxy().status).toMatchObject({ mode: 'auto' });
  });

  it('does not report a failure over the change either', async () => {
    const bridge = installBridge();
    let fail: (error: Error) => void = () => undefined;
    vi.spyOn(bridge, 'proxyStatus').mockReturnValueOnce(
      new Promise((_resolve, reject) => {
        fail = reject;
      }),
    );

    const reading = proxy().load();
    await proxy().apply({ mode: 'auto', url: '' });
    fail(new Error('找不到 Agy 核心组件'));
    await reading;

    expect(proxy().problem).toBe('');
  });
});

describe('handing over the proxy an earlier version kept here', () => {
  const legacy = (url: string) => {
    localStorage.setItem('agy.defaultProxy', JSON.stringify(url));
    localStorage.setItem('agy.proxy', JSON.stringify(url));
  };
  const kept = () => localStorage.getItem('agy.defaultProxy');

  it('becomes the setting of a machine where none was ever made, and is forgotten here', async () => {
    const bridge = installBridge();
    legacy('http://127.0.0.1:7890');

    await proxy().adoptLegacy();

    expect(bridge.controls.proxy()).toMatchObject({ mode: 'manual', url: 'http://127.0.0.1:7890' });
    expect(proxy().status).toMatchObject({ mode: 'manual' });
    expect(kept()).toBeNull();
    expect(localStorage.getItem('agy.proxy')).toBeNull();
  });

  it('does not replace a setting that was already made', async () => {
    const bridge = installBridge({ proxy: { mode: 'auto' } });
    legacy('http://127.0.0.1:7890');

    await proxy().adoptLegacy();

    expect(bridge.controls.proxy()).toMatchObject({ mode: 'auto', url: '' });
    expect(kept()).toBeNull();
  });

  it('does not replace an address kept in the core even while the proxy is off', async () => {
    const bridge = installBridge({ proxy: { mode: 'off', url: 'http://10.0.0.1:3128' } });
    legacy('http://127.0.0.1:7890');

    await proxy().adoptLegacy();

    expect(bridge.controls.proxy()).toMatchObject({ mode: 'off', url: 'http://10.0.0.1:3128' });
  });

  it('is dropped when it is not an address any more', async () => {
    const bridge = installBridge();
    legacy('ftp://nowhere');

    await proxy().adoptLegacy();

    expect(bridge.controls.proxy().mode).toBe('off');
    expect(kept()).toBeNull();
  });

  it('is kept for the next start while the core cannot be asked', async () => {
    const bridge = installBridge();
    vi.spyOn(bridge, 'proxyStatus').mockRejectedValue(new Error('找不到 Agy 核心组件'));
    legacy('http://127.0.0.1:7890');

    await proxy().adoptLegacy();

    expect(kept()).not.toBeNull();
    expect(proxy().problem).toBe('找不到 Agy 核心组件');
  });

  it('is kept for the next start when the core refuses it for now', async () => {
    const bridge = installBridge();
    vi.spyOn(bridge, 'proxySet').mockRejectedValue(new Error('没能保存代理设置'));
    legacy('http://127.0.0.1:7890');

    await proxy().adoptLegacy();

    expect(kept()).not.toBeNull();
  });

  it('asks nothing of the core to change when there is nothing to hand over', async () => {
    const bridge = installBridge();
    const set = vi.spyOn(bridge, 'proxySet');

    await proxy().adoptLegacy();

    expect(set).not.toHaveBeenCalled();
    expect(proxy().status).toMatchObject({ mode: 'off' });
  });
});
