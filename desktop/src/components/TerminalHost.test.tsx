import { fireEvent, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import type { Session, SessionStatus } from '../domain/types';
import { ManagedTerminal, registerTerminal } from '../test/fakeTerminal';
import { loadTerminalGpu } from '../state/prefs';
import { useUi } from '../state/ui';
import { installBridge, resetApp } from '../test/harness';
import { formatPastedPaths } from '../terminal/clipboard';
import { TerminalHost } from './TerminalHost';

vi.mock('../terminal/managed', () => import('../test/fakeTerminal'));

const status = (state: SessionStatus['state'], message = ''): SessionStatus => ({
  mode: 'auto',
  model: '',
  account: '',
  state,
  conversation_id: '',
  message,
  updated_at: 0,
});

const session = (overrides: Partial<Session> = {}): Session => ({
  id: 's1',
  title: 'demo',
  cwd: '/Users/me/demo',
  account: 'auto:Pro',
  model: '',
  status: null,
  ...overrides,
});

function terminal(): ManagedTerminal {
  const created = new ManagedTerminal({ cols: 80, rows: 24 }, { send: vi.fn(), resize: vi.fn(), openLink: vi.fn() });
  registerTerminal('s1', created);
  return created;
}

beforeEach(() => {
  resetApp();
});

describe('TerminalHost', () => {
  it('puts the session’s terminal into its place and gives it the keyboard when visible', () => {
    const shown = terminal();

    const { container } = render(<TerminalHost session={session({ status: status('running') })} active />);

    expect(shown.host).toBe(container.querySelector('.terminal-host__screen'));
    expect(shown.fits).toBeGreaterThan(0);
    expect(shown.focused).toBe(1);
    expect(container.firstElementChild).toHaveAttribute('aria-hidden', 'false');
  });

  it('keeps a terminal in the background out of the way', () => {
    const hidden = terminal();

    const { container } = render(<TerminalHost session={session({ status: status('running') })} active={false} />);

    expect(hidden.host).toBeDefined();
    expect(hidden.focused).toBe(0);
    expect(container.firstElementChild).toHaveAttribute('aria-hidden', 'true');
    expect(screen.queryByRole('status')).not.toBeInTheDocument();
  });

  it('takes the keyboard when it becomes the visible one', () => {
    const shown = terminal();
    const running = session({ status: status('running') });
    const { rerender } = render(<TerminalHost session={running} active={false} />);

    rerender(<TerminalHost session={running} active />);

    expect(shown.focused).toBe(1);
  });

  it('tells its terminal whether it is the one on screen', () => {
    const shown = terminal();
    const running = session({ status: status('running') });
    const { rerender } = render(<TerminalHost session={running} active={false} />);
    expect(shown.visible).toBe(false);

    rerender(<TerminalHost session={running} active />);
    expect(shown.visible).toBe(true);

    rerender(<TerminalHost session={running} active={false} />);
    expect(shown.visible).toBe(false);
  });

  it('lets the user turn the GPU off and on from the context menu, and remembers it', async () => {
    const user = userEvent.setup();
    const shown = terminal();
    const { container } = render(
      <TerminalHost session={session({ status: status('running') })} active />,
    );
    const openMenu = () => {
      fireEvent.contextMenu(container.querySelector('.terminal-host__screen') as Element, {
        clientX: 40,
        clientY: 40,
      });
    };

    openMenu();
    expect(await screen.findByRole('menuitemcheckbox', { name: 'GPU 加速' })).toBeChecked();

    await user.click(screen.getByRole('menuitemcheckbox', { name: 'GPU 加速' }));
    expect(shown.gpu).toBe(false);
    expect(loadTerminalGpu()).toBe(false);
    expect(screen.queryByRole('menu')).not.toBeInTheDocument();

    openMenu();
    expect(await screen.findByRole('menuitemcheckbox', { name: 'GPU 加速' })).not.toBeChecked();

    await user.click(screen.getByRole('menuitemcheckbox', { name: 'GPU 加速' }));
    expect(shown.gpu).toBe(true);
    expect(loadTerminalGpu()).toBe(true);
  });

  it('pastes text, copied files and media from the context menu', async () => {
    const user = userEvent.setup();
    const bridge = installBridge({ clipboard: { kind: 'text', text: 'hello' } });
    const shown = terminal();
    const { container } = render(
      <TerminalHost session={session({ status: status('running') })} active />,
    );
    const paste = async () => {
      fireEvent.contextMenu(container.querySelector('.terminal-host__screen') as Element, {
        clientX: 40,
        clientY: 40,
      });
      await user.click(await screen.findByRole('menuitem', { name: /粘贴/ }));
    };

    await paste();
    await vi.waitFor(() => {
      expect(shown.io.send).toHaveBeenCalledWith('hello');
    });

    const read = vi.spyOn(bridge, 'clipboardRead');
    read.mockResolvedValueOnce({ kind: 'media' });
    await paste();
    await vi.waitFor(() => {
      expect(shown.io.send).toHaveBeenCalledWith('\x16');
    });

    read.mockResolvedValueOnce({ kind: 'files', paths: ['/Users/me/My Files/a.png'] });
    await paste();
    await vi.waitFor(() => {
      expect(shown.io.send).toHaveBeenCalledWith(
        formatPastedPaths(['/Users/me/My Files/a.png']),
      );
    });
  });

  it('routes a paste carrying files through agy media paste and leaves text paste to xterm', async () => {
    const bridge = installBridge({ clipboard: { kind: 'media' } });
    const shown = terminal();
    const { container } = render(
      <TerminalHost session={session({ status: status('running') })} active />,
    );
    const frame = container.querySelector('.terminal-host__frame') as Element;
    const pasteData = (text: string, kinds: readonly string[]) => ({
      clipboardData: {
        items: kinds.map((kind) => ({ kind })),
        files: [],
        getData: (type: string) => (type === 'text/plain' ? text : ''),
      },
    });

    fireEvent.paste(frame, pasteData('', ['file']));
    await vi.waitFor(() => {
      expect(shown.io.send).toHaveBeenCalledWith('\x16');
    });

    vi.spyOn(bridge, 'clipboardRead').mockResolvedValueOnce({ kind: 'text', text: 'from file paste' });
    fireEvent.paste(frame, pasteData('caption', ['file']));
    await vi.waitFor(() => {
      expect(shown.io.send).toHaveBeenCalledWith('from file paste');
    });

    vi.mocked(shown.io.send).mockClear();
    fireEvent.paste(frame, pasteData('hello', ['string']));
    expect(shown.io.send).not.toHaveBeenCalled();
  });

  it('tells the user when the clipboard cannot be read', async () => {
    const user = userEvent.setup();
    const bridge = installBridge();
    vi.spyOn(bridge, 'clipboardRead').mockRejectedValue(new Error('denied'));
    terminal();
    const { container } = render(
      <TerminalHost session={session({ status: status('running') })} active />,
    );

    fireEvent.contextMenu(container.querySelector('.terminal-host__screen') as Element, {
      clientX: 40,
      clientY: 40,
    });
    await user.click(await screen.findByRole('menuitem', { name: /粘贴/ }));

    await vi.waitFor(() => {
      expect(useUi.getState().toasts.map((toast) => toast.message)).toEqual(['未能读取剪贴板']);
    });
  });

  it('says what it is waiting for while a session starts', () => {
    terminal();
    const { rerender } = render(<TerminalHost session={session()} active />);
    expect(screen.getByRole('status')).toHaveTextContent('正在选择额度最充足的账号…');

    rerender(<TerminalHost session={session({ account: 'bob.work@gmail.com' })} active />);
    expect(screen.getByRole('status')).toHaveTextContent('正在使用 bob.work 启动…');
  });

  it('shows what the session reports while it changes account', () => {
    terminal();

    render(<TerminalHost session={session({ status: status('switching', '正在换到 carol…') })} active />);

    expect(screen.getByRole('status')).toHaveTextContent('正在换到 carol…');
  });

  it('shows no overlay once the session runs', () => {
    terminal();

    render(<TerminalHost session={session({ status: status('running') })} active />);

    expect(screen.queryByRole('status')).not.toBeInTheDocument();
  });

  it('supports inline Cmd+F search, Cmd+K clear, scroll-to-bottom button, context menu, and light frame', async () => {
    const user = userEvent.setup();
    const shown = terminal();
    shown.write(new TextEncoder().encode('first error line\nsecond line\nsecond error line'));

    const { container } = render(
      <TerminalHost session={session({ status: status('running') })} active isDark={false} />,
    );

    expect(container.querySelector('.terminal-host__frame')).toHaveClass('is-light');

    // Cmd+F (or Ctrl+F on Windows) opens search bar and selects match.
    const mod = /mac/i.test(navigator.platform) ? { metaKey: true } : { ctrlKey: true };
    fireEvent.keyDown(window, { key: 'f', ...mod });
    const searchInput = await screen.findByRole('textbox', { name: '查找关键字' });
    await user.type(searchInput, 'error');
    expect(screen.getByText('2/2')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: '上一个匹配' }));
    expect(screen.getByText('1/2')).toBeInTheDocument();

    // Esc closes search and refocuses terminal.
    const focusBeforeEsc = shown.focused;
    await user.keyboard('{Escape}');
    expect(screen.queryByRole('search')).not.toBeInTheDocument();
    expect(shown.focused).toBeGreaterThan(focusBeforeEsc);

    // Scroll-to-bottom pill appears when scrolled up and scrolls back on click.
    shown.emitScroll(false);
    const backBtn = await screen.findByRole('button', { name: '回到底部' });
    await user.click(backBtn);
    expect(shown.scrolledToBottom).toBe(1);
    expect(screen.queryByRole('button', { name: '回到底部' })).not.toBeInTheDocument();

    // Right-click menu triggers select-all and clear.
    fireEvent.contextMenu(container.querySelector('.terminal-host__screen') as Element, {
      clientX: 40,
      clientY: 40,
    });
    expect(await screen.findByRole('menu', { name: '终端操作' })).toBeInTheDocument();
    await user.click(screen.getByRole('menuitem', { name: /清屏/ }));
    expect(shown.cleared).toBe(1);

    // Cmd+K (or Ctrl+K on Windows) clears terminal.
    fireEvent.keyDown(window, { key: 'k', ...( /mac/i.test(navigator.platform) ? { metaKey: true } : { ctrlKey: true } ) });
    expect(shown.cleared).toBe(2);
  });
});
