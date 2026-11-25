import { describe, expect, it } from 'vitest';
import { maskProxyCredentials, parseProxyInput, proxyLabel } from './proxy';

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
