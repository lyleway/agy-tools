import '@testing-library/jest-dom/vitest';
import { cleanup } from '@testing-library/react';
import { afterEach, vi } from 'vitest';

/** jsdom cannot draw; text measuring then falls back to its defaults, as it would without a canvas. */
vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue(null);

/** jsdom has no media queries; keep matchMedia stubbed cleanly for UI tests. */
const idleMediaQuery = (query: string): Record<string, unknown> => ({
  matches: false,
  media: query,
  onchange: null,
  addEventListener: () => undefined,
  removeEventListener: () => undefined,
  addListener: () => undefined,
  removeListener: () => undefined,
  dispatchEvent: () => false,
});
Object.defineProperty(window, 'matchMedia', { writable: true, value: idleMediaQuery });

/** jsdom has no layout engine, so nothing ever resizes; observers just have to exist. */
class IdleResizeObserver implements ResizeObserver {
  observe(): void {}
  unobserve(): void {}
  disconnect(): void {}
}
globalThis.ResizeObserver = IdleResizeObserver;

afterEach(() => {
  cleanup();
});
