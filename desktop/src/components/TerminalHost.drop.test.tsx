import { act, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import type { Session } from '../domain/types';
import { ManagedTerminal, registerTerminal } from '../test/fakeTerminal';
import { resetApp } from '../test/harness';
import { formatPastedPaths } from '../terminal/clipboard';
import { TerminalHost } from './TerminalHost';

type DragEvent = {
  payload:
    | { type: 'enter'; paths: string[]; position: { x: number; y: number } }
    | { type: 'over'; position: { x: number; y: number } }
    | { type: 'drop'; paths: string[]; position: { x: number; y: number } }
    | { type: 'leave' };
};

const state = vi.hoisted(() => ({
  tauri: true,
  handler: null as ((event: DragEvent) => void) | null,
  unlisten: vi.fn(),
}));

vi.mock('@tauri-apps/api/core', () => ({ isTauri: () => state.tauri }));
vi.mock('@tauri-apps/api/webview', () => ({
  getCurrentWebview: () => ({
    onDragDropEvent: (handler: (event: DragEvent) => void) => {
      state.handler = handler;
      return Promise.resolve(state.unlisten);
    },
  }),
}));
vi.mock('../terminal/managed', () => import('../test/fakeTerminal'));

const running: Session = {
  id: 's1',
  title: 'demo',
  cwd: '/Users/me/demo',
  account: 'auto:Pro',
  model: '',
  status: {
    mode: 'auto',
    model: '',
    account: 'a@example.com',
    state: 'running',
    conversation_id: 'c1',
    message: '',
    updated_at: 0,
  },
};

function terminal(send: (data: string) => void): ManagedTerminal {
  const created = new ManagedTerminal(
    { cols: 80, rows: 24 },
    { send, resize: vi.fn(), openLink: vi.fn() },
  );
  registerTerminal('s1', created);
  return created;
}

beforeEach(() => {
  resetApp();
  state.tauri = true;
  state.handler = null;
  state.unlisten.mockReset();
});

describe('dropping files on a terminal', () => {
  it('shows a drop hint inside the terminal and pastes the dropped paths for agy', async () => {
    const send = vi.fn<(data: string) => void>();
    terminal(send);
    const { container } = render(<TerminalHost session={running} active />);
    await waitFor(() => {
      expect(state.handler).not.toBeNull();
    });
    const frame = container.querySelector('.terminal-host__frame') as HTMLElement;
    frame.getBoundingClientRect = () => ({
      left: 0,
      top: 0,
      right: 500,
      bottom: 400,
      width: 500,
      height: 400,
      x: 0,
      y: 0,
      toJSON: () => ({}),
    });
    const scale = window.devicePixelRatio || 1;
    const inside = { x: 100 * scale, y: 100 * scale };
    const outside = { x: 900 * scale, y: 100 * scale };

    act(() => {
      state.handler?.({
        payload: { type: 'enter', paths: ['/Users/me/My Files/a.png'], position: inside },
      });
    });
    expect(await screen.findByRole('status')).toHaveTextContent('松开以粘贴文件');

    act(() => {
      state.handler?.({
        payload: { type: 'drop', paths: ['/Users/me/My Files/a.png'], position: inside },
      });
    });
    expect(send).toHaveBeenCalledWith(formatPastedPaths(['/Users/me/My Files/a.png']));
    expect(screen.queryByRole('status')).not.toBeInTheDocument();

    send.mockClear();
    act(() => {
      state.handler?.({
        payload: { type: 'enter', paths: ['/Users/me/a.png'], position: outside },
      });
    });
    expect(screen.queryByRole('status')).not.toBeInTheDocument();
    act(() => {
      state.handler?.({
        payload: { type: 'drop', paths: ['/Users/me/a.png'], position: outside },
      });
    });
    expect(send).not.toHaveBeenCalled();
  });

  it('cleans up its drag listener when the terminal is no longer active', async () => {
    terminal(vi.fn<(data: string) => void>());
    const { rerender } = render(<TerminalHost session={running} active />);
    await waitFor(() => {
      expect(state.handler).not.toBeNull();
    });

    rerender(<TerminalHost session={running} active={false} />);

    expect(state.unlisten).toHaveBeenCalled();
  });
});
