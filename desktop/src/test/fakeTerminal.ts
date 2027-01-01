// Stands in for the xterm-backed terminal in tests: xterm needs a real layout engine, and what
// the tests care about is what the app sends to a terminal and what it asks of it.

import type { ITheme } from '@xterm/xterm';
import type { Grid } from '../terminal/geometry';
import type { TerminalIo, TerminalOptions } from '../terminal/managed';
import type { SearchMatch } from '../terminal/search';

const decoder = new TextDecoder();

/** Every terminal created since the last `forgetTerminals`, oldest first. */
export const created: ManagedTerminal[] = [];
const registry = new Map<string, ManagedTerminal>();

export class ManagedTerminal {
  readonly written: Uint8Array[] = [];
  host: HTMLElement | undefined;
  disposed = false;
  fits = 0;
  focused = 0;
  cleared = 0;
  scrolledToBottom = 0;
  fontSize: number;
  theme: ITheme | undefined;
  /** Whether the terminal is the one on screen, as the view last said. */
  visible = false;
  /** Whether the GPU may draw it, as last said. */
  gpu: boolean;
  selection = '';
  atBottom = true;
  private readonly scrollListeners = new Set<(atBottom: boolean) => void>();

  constructor(
    readonly grid: Grid,
    readonly io: TerminalIo,
    options: TerminalOptions = {},
  ) {
    this.fontSize = options.fontSize ?? 13;
    this.theme = options.theme;
    this.gpu = options.gpu ?? true;
    created.push(this);
  }

  /** Everything written to the screen, as text. */
  get text(): string {
    return this.written.map((bytes) => decoder.decode(bytes)).join('');
  }

  write(bytes: Uint8Array): void {
    this.written.push(bytes);
  }

  attach(host: HTMLElement): void {
    this.host = host;
  }

  fit(): void {
    this.fits += 1;
  }

  focus(): void {
    this.focused += 1;
  }

  setVisible(visible: boolean): void {
    this.visible = visible;
  }

  setGpu(allowed: boolean): void {
    this.gpu = allowed;
  }

  setTheme(theme: ITheme): void {
    this.theme = theme;
  }

  setFontSize(size: number): void {
    this.fontSize = size;
    this.fit();
  }

  clear(): void {
    this.cleared += 1;
    this.written.length = 0;
  }

  scrollToBottom(): void {
    this.scrolledToBottom += 1;
    this.emitScroll(true);
  }

  isAtBottom(): boolean {
    return this.atBottom;
  }

  emitScroll(atBottom: boolean): void {
    this.atBottom = atBottom;
    this.scrollListeners.forEach((listener) => {
      listener(atBottom);
    });
  }

  onScrollChange(listener: (atBottom: boolean) => void): () => void {
    this.scrollListeners.add(listener);
    return () => {
      this.scrollListeners.delete(listener);
    };
  }

  getSelection(): string {
    return this.selection;
  }

  selectAll(): void {
    this.selection = this.text;
  }

  clearSelection(): void {
    this.selection = '';
  }

  findMatches(query: string): SearchMatch[] {
    const needle = query.trim().toLowerCase();
    if (needle === '') return [];
    const lines = this.text.split('\n');
    const matches: SearchMatch[] = [];
    lines.forEach((line, row) => {
      let idx = line.toLowerCase().indexOf(needle);
      while (idx !== -1) {
        matches.push({ row, col: idx, length: needle.length });
        idx = line.toLowerCase().indexOf(needle, idx + needle.length);
      }
    });
    return matches;
  }

  selectMatch(match: SearchMatch): void {
    const line = this.text.split('\n')[match.row] ?? '';
    this.selection = line.slice(match.col, match.col + match.length);
  }

  paste(text: string): void {
    if (text !== '') this.io.send(text);
  }

  pasteMedia(): void {
    this.io.send('\x16');
  }

  dispose(): void {
    this.disposed = true;
    this.scrollListeners.clear();
  }
}

export function registerTerminal(id: string, terminal: ManagedTerminal): void {
  registry.set(id, terminal);
}

export function terminalOf(id: string): ManagedTerminal | undefined {
  return registry.get(id);
}

export function disposeTerminal(id: string): void {
  registry.get(id)?.dispose();
  registry.delete(id);
}

export function setAllTerminalsTheme(theme: ITheme): void {
  registry.forEach((terminal) => {
    terminal.setTheme(theme);
  });
}

export function setAllTerminalsFontSize(size: number): void {
  registry.forEach((terminal) => {
    terminal.setFontSize(size);
  });
}

export function setAllTerminalsGpu(allowed: boolean): void {
  registry.forEach((terminal) => {
    terminal.setGpu(allowed);
  });
}

export function forgetTerminals(): void {
  created.length = 0;
  registry.clear();
}
