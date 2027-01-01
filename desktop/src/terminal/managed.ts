/**
 * One xterm instance per session. It lives outside React so that output arriving before the
 * view exists, and the scrollback of sessions in the background, are kept.
 *
 * [INPUT]
 * - platform/env::isMacOS (POS: 前端平台工具)
 * - terminal/clipboard::decodeBase64Utf8, encodeBase64Utf8, MEDIA_PASTE_KEY (POS: 终端剪贴板工具)
 * - terminal/geometry::Grid (POS: 终端尺寸估算)
 * - terminal/gpu::GpuRenderer (POS: 终端 GPU 渲染)
 * - terminal/search::findBufferMatches, SearchMatch (POS: 终端搜索)
 * - terminal/theme::TERMINAL_FONT, TERMINAL_FONT_SIZE, TERMINAL_LINE_HEIGHT, TERMINAL_THEME (POS:
 *   终端外观)
 * [OUTPUT]
 * - ManagedTerminal: 一个会话的终端
 * - registerTerminal / terminalOf / disposeTerminal: 按会话登记、取用与销毁终端
 * - setAllTerminalsTheme / setAllTerminalsFontSize / setAllTerminalsGpu: 把配色、字号或 GPU 渲染的
 *   开关一次应用到所有终端
 * - TerminalIo / TerminalOptions: 终端接口与配置项
 * [POS] 托管终端。每个会话一个 xterm 实例并放在 React 之外，使视图出现前的输出与后台会话的滚动内容
 *       都不丢失，并提供搜索、字号、主题、滚动控制、媒体粘贴（Ctrl+V）、OSC 52 剪贴板读写与 OSC 9 通知；
 *       屏幕上的那一个终端交给 GPU 绘制，其余用 DOM 渲染器。
 */

import { FitAddon } from '@xterm/addon-fit';
import { WebLinksAddon } from '@xterm/addon-web-links';
import { Terminal, type ITheme } from '@xterm/xterm';
import { isMacOS } from '../platform/env';
import { decodeBase64Utf8, encodeBase64Utf8, MEDIA_PASTE_KEY } from './clipboard';
import type { Grid } from './geometry';
import { GpuRenderer } from './gpu';
import { findBufferMatches, type SearchMatch } from './search';
import {
  clampTerminalFontSize,
  TERMINAL_FONT,
  TERMINAL_FONT_SIZE,
  TERMINAL_LINE_HEIGHT,
  TERMINAL_THEME,
} from './theme';

export interface TerminalIo {
  send: (data: string) => void;
  resize: (cols: number, rows: number) => void;
  openLink: (url: string) => void;
  /** Stores text the terminal program copies with OSC 52. */
  writeClipboard?: (text: string) => void;
  /** Reads clipboard text for an OSC 52 query; empty when unavailable. */
  readClipboard?: () => Promise<string>;
  /** Shows an OSC 9 terminal notification from the running program. */
  notify?: (message: string) => void;
}

export interface TerminalOptions {
  fontSize?: number;
  theme?: ITheme;
  /** Whether the terminal may be drawn by the GPU; on unless said otherwise. */
  gpu?: boolean;
}

export class ManagedTerminal {
  private readonly terminal: Terminal;
  private readonly fitAddon = new FitAddon();
  private readonly io: TerminalIo;
  private readonly gpuRenderer: GpuRenderer;
  private readonly scrollListeners = new Set<(atBottom: boolean) => void>();
  private gpuAllowed: boolean;
  private visible = false;
  private lastAtBottom = true;
  private opened = false;
  private disposed = false;

  constructor(grid: Grid, io: TerminalIo, options: TerminalOptions = {}) {
    this.io = io;
    this.gpuAllowed = options.gpu ?? true;
    this.terminal = new Terminal({
      cols: grid.cols,
      rows: grid.rows,
      fontFamily: TERMINAL_FONT,
      fontSize: clampTerminalFontSize(options.fontSize ?? TERMINAL_FONT_SIZE),
      lineHeight: TERMINAL_LINE_HEIGHT,
      theme: options.theme ?? TERMINAL_THEME,
      cursorBlink: true,
      cursorStyle: 'bar',
      cursorInactiveStyle: 'outline',
      minimumContrastRatio: 3,
      scrollback: 10_000,
      macOptionIsMeta: isMacOS(),
      allowProposedApi: true,
    });
    this.gpuRenderer = new GpuRenderer(this.terminal);
    this.terminal.loadAddon(this.fitAddon);
    this.terminal.loadAddon(
      new WebLinksAddon((_event, url) => {
        io.openLink(url);
      }),
    );
    this.terminal.parser.registerOscHandler(52, (data) => {
      this.handleClipboardOsc(data);
      return true;
    });
    this.terminal.parser.registerOscHandler(9, (data) => {
      if (!data.startsWith('4;')) {
        const message = data.trim();
        if (message !== '') this.io.notify?.(message);
      }
      return true;
    });
    this.terminal.attachCustomKeyEventHandler((event) => {
      // On Windows, let Ctrl+C copy when text is selected, otherwise preserve SIGINT (\x03).
      if (
        !isMacOS() &&
        event.type === 'keydown' &&
        event.ctrlKey &&
        !event.metaKey &&
        !event.altKey &&
        !event.shiftKey &&
        event.key.toLowerCase() === 'c' &&
        this.terminal.hasSelection()
      ) {
        try {
          void navigator.clipboard.writeText(this.terminal.getSelection());
        } catch {
          // Clipboard may be unavailable outside the desktop WebView.
        }
        this.terminal.clearSelection();
        return false;
      }
      return true;
    });
    this.terminal.onData((data) => {
      io.send(data);
    });
    this.terminal.onResize(({ cols, rows }) => {
      io.resize(cols, rows);
    });
    const emitScroll = () => {
      const atBottom = this.isAtBottom();
      if (atBottom !== this.lastAtBottom) {
        this.lastAtBottom = atBottom;
        this.scrollListeners.forEach((listener) => {
          listener(atBottom);
        });
      }
    };
    this.terminal.onScroll(emitScroll);
    this.terminal.onWriteParsed(emitScroll);
  }

  write(bytes: Uint8Array): void {
    if (!this.disposed) this.terminal.write(bytes);
  }

  /** Puts the terminal into `host` (once) and fits it to the space there. */
  attach(host: HTMLElement): void {
    if (!this.opened) {
      this.terminal.open(host);
      this.opened = true;
      this.syncGpu();
    }
    this.fit();
  }

  /** Re-fits to the host; a hidden host has no size and is left alone. */
  fit(): void {
    const host = this.terminal.element?.parentElement;
    if (host && host.clientWidth > 0 && host.clientHeight > 0) this.fitAddon.fit();
  }

  /** Tells the terminal whether it is the one on screen: only that one is worth a GPU context. */
  setVisible(visible: boolean): void {
    this.visible = visible;
    this.syncGpu();
  }

  /** Allows or forbids the GPU; a forbidden or unavailable GPU leaves the DOM renderer drawing. */
  setGpu(allowed: boolean): void {
    this.gpuAllowed = allowed;
    this.syncGpu();
  }

  focus(): void {
    this.terminal.focus();
  }

  setTheme(theme: ITheme): void {
    if (!this.disposed) this.terminal.options.theme = theme;
  }

  setFontSize(size: number): void {
    if (this.disposed) return;
    this.terminal.options.fontSize = clampTerminalFontSize(size);
    this.fit();
  }

  clear(): void {
    if (!this.disposed) this.terminal.clear();
  }

  scrollToBottom(): void {
    if (this.disposed) return;
    this.terminal.scrollToBottom();
    if (!this.lastAtBottom) {
      this.lastAtBottom = true;
      this.scrollListeners.forEach((listener) => {
        listener(true);
      });
    }
  }

  isAtBottom(): boolean {
    const buffer = this.terminal.buffer.active;
    return buffer.viewportY >= buffer.baseY;
  }

  onScrollChange(listener: (atBottom: boolean) => void): () => void {
    this.scrollListeners.add(listener);
    return () => {
      this.scrollListeners.delete(listener);
    };
  }

  getSelection(): string {
    return this.disposed || !this.opened ? '' : this.terminal.getSelection();
  }

  selectAll(): void {
    if (!this.disposed && this.opened) this.terminal.selectAll();
  }

  clearSelection(): void {
    if (!this.disposed && this.opened) this.terminal.clearSelection();
  }

  findMatches(query: string): SearchMatch[] {
    return this.disposed ? [] : findBufferMatches(this.terminal, query);
  }

  selectMatch(match: SearchMatch): void {
    if (this.disposed || !this.opened) return;
    this.terminal.select(match.col, match.row, match.length);
    this.terminal.scrollToLine(match.row);
  }

  paste(text: string): void {
    if (this.disposed || text === '') return;
    if (this.opened) this.terminal.paste(text);
    else this.io.send(text);
  }

  /** Sends Ctrl+V so agy attaches the image, video or files on the system clipboard itself. */
  pasteMedia(): void {
    if (!this.disposed) this.io.send(MEDIA_PASTE_KEY);
  }

  private handleClipboardOsc(data: string): void {
    const separator = data.indexOf(';');
    if (separator < 0) return;
    const selection = data.slice(0, separator);
    if (selection !== '' && selection !== 'c') return;
    const payload = data.slice(separator + 1);
    if (payload === '') return;
    if (payload === '?') {
      const read = this.io.readClipboard;
      if (!read) return;
      void read()
        .then((text) => {
          if (this.disposed) return;
          const base64 = encodeBase64Utf8(text);
          this.io.send(`\x1b]52;${selection === '' ? 'c' : selection};${base64}\x07`);
        })
        .catch(() => undefined);
      return;
    }
    const text = decodeBase64Utf8(payload);
    if (text !== null) this.io.writeClipboard?.(text);
  }

  private syncGpu(): void {
    if (this.disposed || !this.opened) return;
    const wanted = this.visible && this.gpuAllowed;
    if (wanted === this.gpuRenderer.running) return;
    if (wanted) this.gpuRenderer.start();
    else this.gpuRenderer.stop();
    // The two renderers measure a cell differently, so the same space holds a slightly different grid.
    this.fit();
  }

  dispose(): void {
    this.disposed = true;
    this.scrollListeners.clear();
    this.terminal.dispose();
  }
}

const terminals = new Map<string, ManagedTerminal>();

export function registerTerminal(id: string, terminal: ManagedTerminal): void {
  terminals.set(id, terminal);
}

export function terminalOf(id: string): ManagedTerminal | undefined {
  return terminals.get(id);
}

export function disposeTerminal(id: string): void {
  terminals.get(id)?.dispose();
  terminals.delete(id);
}

export function setAllTerminalsTheme(theme: ITheme): void {
  terminals.forEach((terminal) => {
    terminal.setTheme(theme);
  });
}

export function setAllTerminalsFontSize(size: number): void {
  terminals.forEach((terminal) => {
    terminal.setFontSize(size);
  });
}

export function setAllTerminalsGpu(allowed: boolean): void {
  terminals.forEach((terminal) => {
    terminal.setGpu(allowed);
  });
}
