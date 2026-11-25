import { describe, expect, it } from 'vitest';
import { isMacOS, isPrimaryMod, modShortcut } from './env';

describe('platform/env', () => {
  it('detects macOS vs Windows platform strings cleanly', () => {
    expect(isMacOS('MacIntel')).toBe(true);
    expect(isMacOS('MacARM64')).toBe(true);
    expect(isMacOS('Win32')).toBe(false);
    expect(isMacOS('')).toBe(false);
  });

  it('matches metaKey on macOS and ctrlKey on Windows without cross-triggering', () => {
    expect(isPrimaryMod({ metaKey: true, ctrlKey: false, altKey: false }, true)).toBe(true);
    expect(isPrimaryMod({ metaKey: false, ctrlKey: true, altKey: false }, true)).toBe(false);
    expect(isPrimaryMod({ metaKey: false, ctrlKey: true, altKey: false }, false)).toBe(true);
    expect(isPrimaryMod({ metaKey: true, ctrlKey: false, altKey: false }, false)).toBe(false);
    expect(isPrimaryMod({ metaKey: true, ctrlKey: false, altKey: true }, true)).toBe(false);
  });

  it('formats shortcut labels for macOS and Windows', () => {
    expect(modShortcut('N', true)).toBe('⌘N');
    expect(modShortcut('N', false)).toBe('Ctrl+N');
    expect(modShortcut('1', false)).toBe('Ctrl+1');
  });
});
