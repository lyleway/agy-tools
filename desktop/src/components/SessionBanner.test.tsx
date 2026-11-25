import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { connectionProblemOf } from '../domain/session';
import type { Session, SessionStatus } from '../domain/types';
import { useAccounts } from '../state/accounts';
import { useSessions } from '../state/sessions';
import { useUi } from '../state/ui';
import { installBridge, resetApp } from '../test/harness';
import { SessionBanner } from './SessionBanner';

function runningSession(statusOverrides: Partial<SessionStatus> = {}): Session {
  return {
    id: 's-1',
    title: 'demo',
    cwd: '/Users/me/demo',
    account: 'auto',
    model: 'gemini-4-neon-high',
    thoughtLevel: '',
    permissionMode: 'default',
    availableModels: [],
    thoughtLevels: [],
    availableModes: [],
    slashCommands: [],
    ready: true,
    replaying: false,
    timeline: [],
    pendingPermissions: [],
    pendingElicitations: [],
    draft: { text: '', attachments: [] },
    status: {
      mode: 'auto',
      model: 'gemini-4-neon-high',
      account: 'alice@gmail.com',
      state: 'running',
      conversation_id: 'conv-42',
      title: 'demo',
      activity: 'idle',
      message: '',
      updated_at: Date.now() / 1000,
      ...statusOverrides,
    },
  };
}

beforeEach(() => {
  resetApp();
});

describe('SessionBanner connectionProblem', () => {
  it('stays hidden for healthy running sessions', () => {
    const { container } = render(<SessionBanner session={runningSession()} />);
    expect(container).toBeEmptyDOMElement();
  });

  it('offers account switch and accounts dialog on 401 auth failure', async () => {
    installBridge();
    const session = runningSession({ connection_problem: 'auth', connection_problem_at: 100 });
    useSessions.setState({ sessions: [session], activeId: session.id });
    const user = userEvent.setup();

    render(<SessionBanner session={session} />);
    expect(screen.getByText(/401/)).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: '换个账号继续' }));
    expect(useUi.getState().dialogs[0]).toEqual({
      kind: 'new-session',
      preset: {
        cwd: '/Users/me/demo',
        model: 'gemini-4-neon-high',
        proxy: '',
        resume: { conversationId: 'conv-42', replaces: 's-1', unlockModel: true },
      },
    });
  });

  it('offers one-click reconnect on network failure and dismisses on ignore', async () => {
    const bridge = installBridge();
    await useAccounts.getState().load();
    const session = runningSession({ connection_problem: 'network', connection_problem_at: 200 });
    useSessions.setState({ sessions: [session], activeId: session.id });
    const createSpy = vi.spyOn(bridge, 'createSession');
    const user = userEvent.setup();

    render(<SessionBanner session={session} />);
    expect(screen.getByText(/网络连接异常/)).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: '重连恢复' }));
    await waitFor(() => {
      expect(createSpy).toHaveBeenCalledWith(
        expect.objectContaining({ load_id: 'conv-42' }),
        expect.any(Function),
      );
    });

    await user.click(screen.getByRole('button', { name: '忽略' }));
    const updated = useSessions.getState().sessions[0];
    expect(updated).toBeDefined();
    expect(updated && connectionProblemOf(updated)).toBeNull();
  });

  it('preserves session proxy across account switch and network reconnect', async () => {
    const bridge = installBridge();
    await useAccounts.getState().load();
    const session = {
      ...runningSession({ connection_problem: 'network', connection_problem_at: 300 }),
      proxy: 'http://127.0.0.1:7890',
    };
    useSessions.setState({ sessions: [session], activeId: session.id });
    const createSpy = vi.spyOn(bridge, 'createSession');
    const user = userEvent.setup();

    render(<SessionBanner session={session} />);
    await user.click(screen.getByRole('button', { name: '重连恢复' }));
    await waitFor(() => {
      expect(createSpy).toHaveBeenCalledWith(
        expect.objectContaining({ load_id: 'conv-42', proxy: 'http://127.0.0.1:7890' }),
        expect.any(Function),
      );
    });
  });
});
