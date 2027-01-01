import { describe, expect, it } from 'vitest';
import {
  decodeBase64Utf8,
  encodeBase64Utf8,
  formatPastedPaths,
  hasFilePaste,
} from './clipboard';

const clipboard = (text: string, kinds: readonly string[]) => ({
  items: kinds.map((kind) => ({ kind })),
  getData: (type: string) => (type === 'text/plain' ? text : ''),
});

describe('terminal clipboard helpers', () => {
  it('detects file/media pastes and leaves plain text pastes alone', () => {
    expect(hasFilePaste(null)).toBe(false);
    expect(hasFilePaste(clipboard('hello', ['string']))).toBe(false);
    expect(hasFilePaste(clipboard('', ['string']))).toBe(false);
    expect(hasFilePaste(clipboard('hello', ['file']))).toBe(true);
    expect(hasFilePaste(clipboard('', ['string', 'file']))).toBe(true);
    expect(hasFilePaste({ ...clipboard('', []), files: [{}] })).toBe(true);
  });

  it('quotes pasted paths for macOS shells and Windows terminals', () => {
    expect(formatPastedPaths(['/Users/me/demo/a.png'], true)).toBe('/Users/me/demo/a.png');
    expect(formatPastedPaths(['/Users/me/My Files/a (1).png'], true)).toBe(
      '/Users/me/My\\ Files/a\\ \\(1\\).png',
    );
    expect(formatPastedPaths(['/Users/me/中文 图.png', ''], true)).toBe(
      '/Users/me/中文\\ 图.png',
    );
    expect(formatPastedPaths(['C:\\Users\\me\\a.png'], false)).toBe('C:\\Users\\me\\a.png');
    expect(formatPastedPaths(['C:\\Users\\me\\My Files\\a.png'], false)).toBe(
      '"C:\\Users\\me\\My Files\\a.png"',
    );
  });

  it('round-trips UTF-8 text through base64 and rejects malformed payloads', () => {
    expect(encodeBase64Utf8('hello')).toBe('aGVsbG8=');
    expect(decodeBase64Utf8('aGVsbG8=')).toBe('hello');
    const text = '用户复制了一段中文 + emoji 🚀';
    expect(decodeBase64Utf8(encodeBase64Utf8(text))).toBe(text);
    expect(encodeBase64Utf8('中文')).toBe('5Lit5paH');
    expect(decodeBase64Utf8('5Lit5paH')).toBe('中文');
    expect(decodeBase64Utf8('not base64!')).toBeNull();
    expect(decodeBase64Utf8('a')).toBeNull();
  });
});
