import { describe, expect, it } from 'vitest';
import {
  hostsText,
  maskProxyCredentials,
  parseHosts,
  parseProxyInput,
  proxyLabel,
  proxySummary,
} from './proxy';
import type { ProxyStatus } from './proxy';

describe('parseProxyInput', () => {
  it('accepts empty values as following the system environment', () => {
    expect(parseProxyInput('')).toEqual({ ok: true, value: '' });
    expect(parseProxyInput('   ')).toEqual({ ok: true, value: '' });
  });

  it('normalizes bare host:port and explicit schemes', () => {
    expect(parseProxyInput('127.0.0.1:7890')).toEqual({ ok: true, value: 'http://127.0.0.1:7890' });
    expect(parseProxyInput('SOCKS5://127.0.0.1:1080/')).toEqual({
      ok: true,
      value: 'socks5://127.0.0.1:1080',
    });
    expect(parseProxyInput('socks5h://user:pass@127.0.0.1:1080')).toEqual({
      ok: true,
      value: 'socks5h://user:pass@127.0.0.1:1080',
    });
    expect(parseProxyInput('[::1]:7897')).toEqual({ ok: true, value: 'http://[::1]:7897' });
    expect(parseProxyInput('https://proxy.example.com')).toEqual({
      ok: true,
      value: 'https://proxy.example.com',
    });
    expect(parseProxyInput('http://user%40mail:pass@127.0.0.1:7890')).toEqual({
      ok: true,
      value: 'http://user%40mail:pass@127.0.0.1:7890',
    });
  });

  it('rejects unsupported schemes, missing ports, bad ports, and whitespace', () => {
    expect(parseProxyInput('ftp://127.0.0.1:7890').ok).toBe(false);
    expect(parseProxyInput('127.0.0.1').ok).toBe(false);
    expect(parseProxyInput(':7890').ok).toBe(false);
    expect(parseProxyInput('127.0.0.1:0').ok).toBe(false);
    expect(parseProxyInput('127.0.0.1:65536').ok).toBe(false);
    expect(parseProxyInput('http://127.0.0.1:7890/path').ok).toBe(false);
    expect(parseProxyInput('http://127.0.0.1:7890 extra').ok).toBe(false);
    expect(parseProxyInput('http://user@mail:pass@127.0.0.1:7890').ok).toBe(false);
    expect(parseProxyInput('http://127.0.0.1\\bad:7890').ok).toBe(false);
  });
});

describe('proxy display masking', () => {
  it('strips embedded credentials from labels and tooltips', () => {
    expect(maskProxyCredentials('socks5://alice:secret@127.0.0.1:1080')).toBe('socks5://127.0.0.1:1080');
    expect(proxyLabel('http://alice:secret@127.0.0.1:7890')).toBe('127.0.0.1:7890');
    expect(proxyLabel('socks5h://alice:secret@127.0.0.1:1080')).toBe('socks5h://127.0.0.1:1080');
    expect(proxyLabel('https://proxy.example.com:8443')).toBe('https://proxy.example.com:8443');
  });
});

describe('proxySummary', () => {
  const status = (changes: Partial<ProxyStatus>): ProxyStatus => ({
    mode: 'off',
    url: '',
    bypass: ['.local'],
    effective: null,
    ...changes,
  });
  const through = (url: string, source: 'saved' | 'local' | 'environment', reachable = true) => ({
    url,
    source,
    reachable,
  });

  it('says sessions follow the system network environment while the setting is off', () => {
    expect(proxySummary(status({}))).toEqual({ text: '跟随系统网络环境', trouble: false });
  });

  it('names the address of a manual proxy without the scheme everybody assumes', () => {
    expect(
      proxySummary(status({ mode: 'manual', url: 'http://127.0.0.1:7890', effective: through('http://127.0.0.1:7890', 'saved') })),
    ).toEqual({ text: '127.0.0.1:7890', trouble: false });
  });

  it('names what the automatic search found, and when it found nothing', () => {
    expect(
      proxySummary(status({ mode: 'auto', effective: through('socks5://127.0.0.1:1080', 'local') })),
    ).toEqual({ text: '自动识别 · socks5://127.0.0.1:1080', trouble: false });
    expect(proxySummary(status({ mode: 'auto' }))).toEqual({
      text: '自动识别 · 没有找到代理',
      trouble: true,
    });
  });

  it('says a manual proxy has no address yet', () => {
    expect(proxySummary(status({ mode: 'manual' }))).toEqual({
      text: '手动指定 · 还没有填写地址',
      trouble: true,
    });
  });

  it('reports a proxy that does not answer as trouble', () => {
    expect(
      proxySummary(
        status({ mode: 'manual', url: 'http://10.0.0.1:3128', effective: through('http://10.0.0.1:3128', 'saved', false) }),
      ),
    ).toEqual({ text: '10.0.0.1:3128', trouble: true });
  });

  it('says so when the terminal environment already names the proxy that wins', () => {
    expect(
      proxySummary(
        status({ mode: 'manual', url: 'http://127.0.0.1:7890', effective: through('http://alice:***@proxy.corp:3128', 'environment') }),
      ),
    ).toEqual({ text: '沿用终端环境里的代理 proxy.corp:3128', trouble: false });
    expect(
      proxySummary(status({ effective: through('http://proxy.corp:3128', 'environment', false) })).trouble,
    ).toBe(true);
  });
});

describe('the hosts that skip the proxy', () => {
  it('are read from a box whatever separates them', () => {
    expect(parseHosts('.corp.com, 10.0.0.0/8\n*.lan；foo.bar')).toEqual([
      '.corp.com',
      '10.0.0.0/8',
      '*.lan',
      'foo.bar',
    ]);
    expect(parseHosts('  ')).toEqual([]);
  });

  it('are written back separated by commas', () => {
    expect(hostsText(['.corp.com', '10.0.0.0/8'])).toBe('.corp.com, 10.0.0.0/8');
    expect(hostsText([])).toBe('');
  });
});
