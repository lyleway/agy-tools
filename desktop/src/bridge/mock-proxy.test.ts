import { describe, expect, it } from 'vitest';
import { createMockBridge } from './mock';

describe('the simulated network proxy', () => {
  it('starts off, going nowhere, with the usual hosts kept direct', async () => {
    const bridge = createMockBridge();

    await expect(bridge.proxyStatus()).resolves.toEqual({
      mode: 'off',
      url: '',
      bypass: ['.local'],
      effective: null,
    });
    expect(bridge.controls.proxy()).toEqual({ mode: 'off', url: '', bypass: ['.local'] });
  });

  it('goes through a manual address, saved in its canonical form, with the credentials hidden in the report', async () => {
    const bridge = createMockBridge();

    const status = await bridge.proxySet('manual', 'socks5h://alice:secret@127.0.0.1:7890');

    expect(status).toMatchObject({
      mode: 'manual',
      url: 'socks5h://alice:secret@127.0.0.1:7890',
      effective: { url: 'socks5h://127.0.0.1:7890', source: 'saved', reachable: true },
    });
    expect(status.warning).toBeUndefined();
  });

  it('keeps the manual address while another mode is chosen', async () => {
    const bridge = createMockBridge();
    await bridge.proxySet('manual', '127.0.0.1:7890');

    const off = await bridge.proxySet('off', '');

    expect(off).toMatchObject({ mode: 'off', url: 'http://127.0.0.1:7890', effective: null });
  });

  it('refuses a manual proxy without a usable address and changes nothing', async () => {
    const bridge = createMockBridge();

    await expect(bridge.proxySet('manual', '')).rejects.toThrow('请填写代理地址');
    await expect(bridge.proxySet('manual', 'ftp://127.0.0.1:21')).rejects.toThrow('仅支持 http');
    expect(bridge.controls.proxy().mode).toBe('off');
  });

  it('finds the proxy software the machine runs when asked to look, and says when there is none', async () => {
    const found = createMockBridge({ proxyFound: 'http://127.0.0.1:7897' });
    await expect(found.proxySet('auto', '')).resolves.toMatchObject({
      mode: 'auto',
      effective: { url: 'http://127.0.0.1:7897', source: 'local' },
    });

    const none = createMockBridge();
    const status = await none.proxySet('auto', '');
    expect(status.effective).toBeNull();
    expect(status.warning).toContain('没有找到可用的代理');
  });

  it('lets a proxy the terminal environment names win, and says so', async () => {
    const bridge = createMockBridge({ proxyEnvironment: 'http://alice:secret@proxy.corp:3128' });

    const status = await bridge.proxySet('manual', '127.0.0.1:7890');

    expect(status.effective).toEqual({ url: 'http://proxy.corp:3128', source: 'environment', reachable: true });
    expect(status.warning).toBe('环境变量已指定代理 http://proxy.corp:3128，它会优先于这里的设置');
    expect(JSON.stringify(status)).not.toContain('secret');
  });

  it('says a manual proxy has no address when the setting began that way', async () => {
    const bridge = createMockBridge({ proxy: { mode: 'manual' } });

    await expect(bridge.proxyStatus()).resolves.toMatchObject({ warning: '还没有填写代理地址' });
  });

  it('replaces the hosts that skip the proxy, and names one that cannot be listed', async () => {
    const bridge = createMockBridge();

    await expect(bridge.proxyBypass(['.corp.com', '10.0.0.0/8'])).resolves.toMatchObject({
      bypass: ['.corp.com', '10.0.0.0/8'],
    });
    await expect(bridge.proxyBypass([])).resolves.toMatchObject({ bypass: [] });
    await expect(bridge.proxyBypass(['ok.com', 'bad host'])).rejects.toThrow('“bad host”');
    expect(bridge.controls.proxy().bypass).toEqual([]);
  });
});
