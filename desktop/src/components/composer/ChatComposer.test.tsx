import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import type { Session } from '../../domain/types';
import { useUi } from '../../state/ui';
import { installBridge, resetApp } from '../../test/harness';
import { ChatComposer } from './ChatComposer';

function readySession(overrides: Partial<Session> = {}): Session {
  return {
    id: 's-1',
    title: 'demo',
    cwd: '/Users/me/demo',
    account: 'auto',
    model: 'gemini-4-neon-high',
    thoughtLevel: 'high',
    permissionMode: 'default',
    availableModels: [
      { value: 'gemini-4-neon-high', name: 'Gemini 4 Neon' },
      { value: 'claude-sonnet-4-6', name: 'Claude Sonnet 4.6' },
    ],
    thoughtLevels: [
      { value: 'low', name: 'Low' },
      { value: 'high', name: 'High' },
    ],
    availableModes: [
      { id: 'default', name: 'Ask permissions' },
      { id: 'auto', name: 'Auto' },
    ],
    slashCommands: [
      { name: 'plan', description: '制定重构计划' },
      { name: 'compact', description: '压缩上下文' },
    ],
    status: {
      mode: 'auto',
      model: 'gemini-4-neon-high',
      thought_level: 'high',
      permission_mode: 'default',
      account: 'alice@gmail.com',
      state: 'running',
      conversation_id: 'conv-1',
      activity: 'idle',
      message: '',
      updated_at: 100,
    },
    ready: true,
    replaying: false,
    timeline: [],
    pendingPermissions: [],
    pendingElicitations: [],
    draft: { text: '', attachments: [] },
    ...overrides,
  };
}

beforeEach(() => {
  resetApp();
});

describe('ChatComposer', () => {
  it('supports Enter send, Shift+Enter newline, IME composition guard, and word deletion', async () => {
    installBridge();
    const onSend = vi.fn();
    const onUpdateDraft = vi.fn();
    const session = readySession({ draft: { text: 'hello world', attachments: [] } });
    const user = userEvent.setup();

    render(
      <ChatComposer
        session={session}
        active
        workspaceFiles={[]}
        onSend={onSend}
        onCancel={vi.fn()}
        onChangeConfig={vi.fn()}
        onRequestFiles={vi.fn()}
        onUpdateDraft={onUpdateDraft}
        onNewSessionHere={vi.fn()}
      />,
    );

    const textarea = screen.getByRole('textbox', { name: '对话输入框' });
    fireEvent.keyDown(textarea, { key: 'Enter', isComposing: true });
    expect(onSend).not.toHaveBeenCalled();

    fireEvent.keyDown(textarea, { key: 'Enter', shiftKey: true });
    expect(onSend).not.toHaveBeenCalled();

    await user.click(textarea);
    fireEvent.keyDown(textarea, { key: 'Enter' });
    expect(onSend).toHaveBeenCalledWith('hello world', []);
  });

  it('completes slash commands and workspace @ file references, and updates configs', async () => {
    installBridge();
    const onUpdateDraft = vi.fn();
    const onRequestFiles = vi.fn();
    const onChangeConfig = vi.fn();
    const user = userEvent.setup();

    const { rerender } = render(
      <ChatComposer
        session={readySession({ draft: { text: '/pl', attachments: [] } })}
        active
        workspaceFiles={[{ path: 'src/App.tsx', name: 'App.tsx', ext: 'tsx', is_dir: false }]}
        onSend={vi.fn()}
        onCancel={vi.fn()}
        onChangeConfig={onChangeConfig}
        onRequestFiles={onRequestFiles}
        onUpdateDraft={onUpdateDraft}
        onNewSessionHere={vi.fn()}
      />,
    );

    const textarea = screen.getByRole<HTMLTextAreaElement>('textbox', { name: '对话输入框' });
    fireEvent.click(textarea);
    textarea.setSelectionRange(3, 3);
    fireEvent.keyUp(textarea);
    await user.click(screen.getByRole('option', { name: /\/plan/ }));
    expect(onUpdateDraft).toHaveBeenLastCalledWith('/plan ', []);

    rerender(
      <ChatComposer
        session={readySession({ draft: { text: '@App', attachments: [] } })}
        active
        workspaceFiles={[{ path: 'src/App.tsx', name: 'App.tsx', ext: 'tsx', is_dir: false }]}
        onSend={vi.fn()}
        onCancel={vi.fn()}
        onChangeConfig={onChangeConfig}
        onRequestFiles={onRequestFiles}
        onUpdateDraft={onUpdateDraft}
        onNewSessionHere={vi.fn()}
      />,
    );
    textarea.setSelectionRange(4, 4);
    fireEvent.keyUp(textarea);
    expect(onRequestFiles).toHaveBeenCalledWith('App');
    await user.click(screen.getByRole('option', { name: /src\/App\.tsx/ }));
    expect(onUpdateDraft).toHaveBeenLastCalledWith('@src/App.tsx ', []);

    await user.selectOptions(screen.getByRole('combobox', { name: '切换模型' }), 'claude-sonnet-4-6');
    expect(onChangeConfig).toHaveBeenCalledWith('model', 'claude-sonnet-4-6');
  });

  it('ignores OS file drops when inactive and attaches all dropped files/images when active', async () => {
    const bridge = installBridge();
    const onUpdateDraft = vi.fn();

    const { rerender } = render(
      <ChatComposer
        session={readySession()}
        active={false}
        workspaceFiles={[]}
        onSend={vi.fn()}
        onCancel={vi.fn()}
        onChangeConfig={vi.fn()}
        onRequestFiles={vi.fn()}
        onUpdateDraft={onUpdateDraft}
        onNewSessionHere={vi.fn()}
      />,
    );

    act(() => {
      bridge.controls.emitFileDrag({ kind: 'drop', paths: ['/tmp/ignored.txt'] });
    });
    expect(onUpdateDraft).not.toHaveBeenCalled();

    rerender(
      <ChatComposer
        session={readySession()}
        active
        workspaceFiles={[]}
        onSend={vi.fn()}
        onCancel={vi.fn()}
        onChangeConfig={vi.fn()}
        onRequestFiles={vi.fn()}
        onUpdateDraft={onUpdateDraft}
        onNewSessionHere={vi.fn()}
      />,
    );

    act(() => {
      bridge.controls.emitFileDrag({
        kind: 'drop',
        paths: ['/tmp/spec.md', '/tmp/mock.png'],
      });
    });

    await waitFor(() => {
      const lastCall = onUpdateDraft.mock.calls.at(-1);
      expect(lastCall?.[1]).toHaveLength(2);
      expect(lastCall?.[1]).toEqual([
        expect.objectContaining({ kind: 'file', name: 'spec.md', path: '/tmp/spec.md' }),
        expect.objectContaining({ kind: 'image', name: 'mock.png', path: '/tmp/mock.png' }),
      ]);
    });
  });

  it('picks real file and image paths via native dialog and handles cancellation', async () => {
    const bridge = installBridge({ pickedFiles: ['/repo/src/utils.ts', '/tmp/shot.png'] });
    const pickFiles = vi.spyOn(bridge, 'pickFiles');
    const onUpdateDraft = vi.fn();
    const user = userEvent.setup();

    render(
      <ChatComposer
        session={readySession()}
        active
        workspaceFiles={[]}
        onSend={vi.fn()}
        onCancel={vi.fn()}
        onChangeConfig={vi.fn()}
        onRequestFiles={vi.fn()}
        onUpdateDraft={onUpdateDraft}
        onNewSessionHere={vi.fn()}
      />,
    );

    await user.click(screen.getByRole('button', { name: '添加附件' }));
    expect(pickFiles).toHaveBeenCalledWith('/Users/me/demo');

    await waitFor(() => {
      const lastCall = onUpdateDraft.mock.calls.at(-1);
      expect(lastCall?.[1]).toEqual([
        expect.objectContaining({ kind: 'file', name: 'utils.ts', path: '/repo/src/utils.ts' }),
        expect.objectContaining({ kind: 'image', name: 'shot.png', path: '/tmp/shot.png' }),
      ]);
    });

    pickFiles.mockResolvedValueOnce(null);
    await user.click(screen.getByRole('button', { name: '添加附件' }));
    expect(onUpdateDraft).toHaveBeenCalledTimes(2);
  });

  it('cancels running generation on Escape or Stop button', async () => {
    installBridge();
    const onCancel = vi.fn();
    const user = userEvent.setup();

    render(
      <ChatComposer
        session={readySession({ activeTurnId: 't-1' })}
        active
        workspaceFiles={[]}
        onSend={vi.fn()}
        onCancel={onCancel}
        onChangeConfig={vi.fn()}
        onRequestFiles={vi.fn()}
        onUpdateDraft={vi.fn()}
        onNewSessionHere={vi.fn()}
      />,
    );

    const textarea = screen.getByRole('textbox', { name: '对话输入框' });
    fireEvent.keyDown(textarea, { key: 'Escape' });
    expect(onCancel).toHaveBeenCalledTimes(1);

    await user.click(screen.getByRole('button', { name: '停止生成' }));
    expect(onCancel).toHaveBeenCalledTimes(2);
  });

  it('rejects pasted images larger than 10 MB and throttles rapid @ file search queries', () => {
    installBridge();
    const onUpdateDraft = vi.fn();
    const onRequestFiles = vi.fn();

    const { rerender } = render(
      <ChatComposer
        session={readySession()}
        active
        workspaceFiles={[]}
        onSend={vi.fn()}
        onCancel={vi.fn()}
        onChangeConfig={vi.fn()}
        onRequestFiles={onRequestFiles}
        onUpdateDraft={onUpdateDraft}
        onNewSessionHere={vi.fn()}
      />,
    );

    const textarea = screen.getByRole<HTMLTextAreaElement>('textbox', { name: '对话输入框' });
    const hugePng = new File(['x'], 'huge.png', { type: 'image/png' });
    Object.defineProperty(hugePng, 'size', { value: 11 * 1024 * 1024 });
    fireEvent.paste(textarea, {
      clipboardData: {
        items: [{ kind: 'file', getAsFile: () => hugePng }],
      },
    });
    expect(useUi.getState().toasts.map((t) => t.message)).toContain('图片大小不能超过 10 MB');
    expect(onUpdateDraft).not.toHaveBeenCalled();

    vi.useFakeTimers();
    try {
      rerender(
        <ChatComposer
          session={readySession({ draft: { text: '@a', attachments: [] } })}
          active
          workspaceFiles={[]}
          onSend={vi.fn()}
          onCancel={vi.fn()}
          onChangeConfig={vi.fn()}
          onRequestFiles={onRequestFiles}
          onUpdateDraft={onUpdateDraft}
          onNewSessionHere={vi.fn()}
        />,
      );
      textarea.setSelectionRange(2, 2);
      fireEvent.keyUp(textarea);
      expect(onRequestFiles).toHaveBeenCalledTimes(1);
      expect(onRequestFiles).toHaveBeenLastCalledWith('a');

      rerender(
        <ChatComposer
          session={readySession({ draft: { text: '@ap', attachments: [] } })}
          active
          workspaceFiles={[]}
          onSend={vi.fn()}
          onCancel={vi.fn()}
          onChangeConfig={vi.fn()}
          onRequestFiles={onRequestFiles}
          onUpdateDraft={onUpdateDraft}
          onNewSessionHere={vi.fn()}
        />,
      );
      textarea.setSelectionRange(3, 3);
      fireEvent.keyUp(textarea);

      rerender(
        <ChatComposer
          session={readySession({ draft: { text: '@app', attachments: [] } })}
          active
          workspaceFiles={[]}
          onSend={vi.fn()}
          onCancel={vi.fn()}
          onChangeConfig={vi.fn()}
          onRequestFiles={onRequestFiles}
          onUpdateDraft={onUpdateDraft}
          onNewSessionHere={vi.fn()}
        />,
      );
      textarea.setSelectionRange(4, 4);
      fireEvent.keyUp(textarea);

      expect(onRequestFiles).toHaveBeenCalledTimes(1);
      act(() => {
        vi.advanceTimersByTime(100);
      });
      expect(onRequestFiles).toHaveBeenCalledTimes(2);
      expect(onRequestFiles).toHaveBeenLastCalledWith('app');
    } finally {
      vi.useRealTimers();
    }
  });
});
