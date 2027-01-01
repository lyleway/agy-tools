import type { Terminal } from '@xterm/xterm';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { disposeTerminal, ManagedTerminal, registerTerminal, terminalOf } from './managed';

const encoder = new TextEncoder();

function create() {
  const io = {
    send: vi.fn(),
    resize: vi.fn(),
    openLink: vi.fn(),
    writeClipboard: vi.fn(),
    readClipboard: vi.fn().mockResolvedValue('from clipboard'),
    notify: vi.fn(),
  };
  const managed = new ManagedTerminal({ cols: 80, rows: 24 }, io);
  /** The xterm instance inside, for looking at what it holds. */
  const xterm = (managed as unknown as { terminal: Terminal }).terminal;
  return { io, managed, xterm };
}

const firstLine = (xterm: Terminal): string => xterm.buffer.active.getLine(0)?.translateToString(true) ?? '';

afterEach(() => {
  document.body.replaceChildren();
});

describe('ManagedTerminal', () => {
  it('keeps what arrives before there is a screen to show it on', async () => {
    const { managed, xterm } = create();

    managed.write(encoder.encode('hello'));

    await vi.waitFor(() => {
      expect(firstLine(xterm)).toBe('hello');
    });
  });

  it('opens on the first host only', () => {
    const { managed, xterm } = create();
    const first = document.body.appendChild(document.createElement('div'));
    const second = document.body.appendChild(document.createElement('div'));

    managed.attach(first);
    managed.attach(second);

    expect(xterm.element?.parentElement).toBe(first);
    expect(second.childElementCount).toBe(0);
  });

  it('leaves its size alone while its host has none', () => {
    const { io, managed } = create();
    managed.attach(document.body.appendChild(document.createElement('div')));

    managed.fit();

    expect(io.resize).not.toHaveBeenCalled();
  });

  it('sends what is typed to the session', () => {
    const { io, xterm } = create();

    xterm.input('ls\r', true);

    expect(io.send).toHaveBeenCalledWith('ls\r');
  });

  it('reports size changes to the session', () => {
    const { io, xterm } = create();

    xterm.resize(100, 30);

    expect(io.resize).toHaveBeenCalledWith(100, 30);
  });

  it('ignores output after it is disposed', () => {
    const { managed } = create();

    managed.dispose();

    expect(() => {
      managed.write(encoder.encode('late'));
    }).not.toThrow();
  });

  it('finds ASCII and CJK matches in the buffer and selects them with exact column width', async () => {
    const { managed } = create();
    managed.attach(document.body.appendChild(document.createElement('div')));

    managed.write(encoder.encode('第一行 alpha\r\n中文 beta ALPHA'));
    await vi.waitFor(() => {
      expect(managed.findMatches('alpha')).toHaveLength(2);
    });

    const cjkMatches = managed.findMatches('beta');
    expect(cjkMatches).toEqual([{ row: 1, col: 5, length: 4 }]);
    const firstMatch = cjkMatches[0];
    expect(firstMatch).toBeDefined();
    if (firstMatch) managed.selectMatch(firstMatch);
    expect(managed.getSelection()).toBe('beta');
  });

  it('updates font size clamped to bounds, updates theme, clears, and pastes safely before and after attach', () => {
    const { io, managed, xterm } = create();

    // Calling selection/paste before attach must not throw.
    managed.selectAll();
    managed.clearSelection();
    managed.selectMatch({ row: 0, col: 0, length: 1 });
    managed.paste('early');
    expect(io.send).toHaveBeenCalledWith('early');

    managed.attach(document.body.appendChild(document.createElement('div')));
    managed.setFontSize(30);
    expect(xterm.options.fontSize).toBe(20);
    managed.setFontSize(5);
    expect(xterm.options.fontSize).toBe(11);

    managed.setTheme({ background: '#fafbfe' });
    expect(xterm.options.theme?.background).toBe('#fafbfe');

    managed.paste('hello');
    expect(io.send).toHaveBeenCalledWith('hello');

    managed.pasteMedia();
    expect(io.send).toHaveBeenCalledWith('\x16');

    expect(() => {
      managed.clear();
    }).not.toThrow();
  });

  it('handles OSC 52 clipboard copies and queries', async () => {
    const { io, managed } = create();
    managed.write(encoder.encode('\x1b]52;c;5Lit5paH\x07'));
    await vi.waitFor(() => {
      expect(io.writeClipboard).toHaveBeenCalledWith('中文');
    });

    managed.write(encoder.encode('\x1b]52;c;?\x07'));
    await vi.waitFor(() => {
      expect(io.send).toHaveBeenCalledWith('\x1b]52;c;ZnJvbSBjbGlwYm9hcmQ=\x07');
    });

    io.writeClipboard.mockClear();
    managed.write(encoder.encode('\x1b]52;p;SGVsbG8=\x07'));
    expect(io.writeClipboard).not.toHaveBeenCalled();
  });

  it('shows OSC 9 terminal notifications and ignores progress reports', async () => {
    const { io, managed } = create();

    managed.write(encoder.encode('\x1b]9;Build finished\x07'));
    await vi.waitFor(() => {
      expect(io.notify).toHaveBeenCalledWith('Build finished');
    });

    io.notify.mockClear();
    managed.write(encoder.encode('\x1b]9;4;1;50\x07'));
    expect(io.notify).not.toHaveBeenCalled();
  });

  it('forwards Ctrl+V and the voice function keys to the program', () => {
    const { io, managed, xterm } = create();
    managed.attach(document.body.appendChild(document.createElement('div')));
    const textarea = xterm.textarea;
    expect(textarea).toBeDefined();
    if (!textarea) return;
    const press = (key: string, code: string, keyCode: number, modifiers: KeyboardEventInit = {}) => {
      const event = new KeyboardEvent('keydown', {
        key,
        code,
        bubbles: true,
        cancelable: true,
        ...modifiers,
      });
      Object.defineProperty(event, 'keyCode', { value: keyCode });
      textarea.dispatchEvent(event);
    };

    press('v', 'KeyV', 86, { ctrlKey: true });
    expect(io.send).toHaveBeenCalledWith('\x16');

    io.send.mockClear();
    press('F5', 'F5', 116);
    expect(io.send).toHaveBeenCalledWith('\x1b[15~');

    io.send.mockClear();
    press('F6', 'F6', 117);
    expect(io.send).toHaveBeenCalledWith('\x1b[17~');

    io.send.mockClear();
    press('F7', 'F7', 118);
    expect(io.send).toHaveBeenCalledWith('\x1b[18~');
  });
});

describe('ManagedTerminal where there is no WebGL', () => {
  it('keeps drawing with the DOM renderer when it comes on screen', async () => {
    const { managed, xterm } = create();
    const host = document.body.appendChild(document.createElement('div'));
    managed.attach(host);

    expect(() => {
      managed.setVisible(true);
    }).not.toThrow();
    managed.write(encoder.encode('still here'));

    await vi.waitFor(() => {
      expect(firstLine(xterm)).toBe('still here');
    });
    expect(host.querySelector('.xterm-rows')).not.toBeNull();
    expect(host.querySelector('canvas')).toBeNull();
  });
});

describe('the terminal registry', () => {
  it('finds a session’s terminal until it is disposed of', () => {
    const { managed } = create();
    const dispose = vi.spyOn(managed, 'dispose');

    registerTerminal('s1', managed);
    expect(terminalOf('s1')).toBe(managed);

    disposeTerminal('s1');
    expect(dispose).toHaveBeenCalledTimes(1);
    expect(terminalOf('s1')).toBeUndefined();
  });

  it('does nothing for a session it does not know', () => {
    expect(() => {
      disposeTerminal('unknown');
    }).not.toThrow();
  });
});
