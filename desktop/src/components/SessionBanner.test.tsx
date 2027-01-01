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

vi.mock('../terminal/managed', () => import('../test/fakeTerminal'));

function runningSession(statusOverrides: Partial<SessionStatus> = {}): Session {
  return {
    id: 's-1',
    title: 'demo',
    cwd: '/Users/me/demo',
    account: 'auto:Pro',
    model: 'gemini-4-neon-high',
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

  it('shows the reason of a failed swap on a running session', () => {
    render(
      <SessionBanner
        session={runningSession({ message: '分组「Pro」里的其它账号额度均不足，保持当前会话' })}
      />,
    );
    expect(screen.getByRole('status')).toHaveTextContent('分组「Pro」里的其它账号额度均不足，保持当前会话');
  });

  it('opens Account Management focused on the session account from the auth banner', async () => {
    installBridge();
    const session = runningSession({ connection_problem: 'auth', connection_problem_at: 100 });
    render(<SessionBanner session={session} />);
    const user = userEvent.setup();

    await user.click(screen.getByRole('button', { name: '账号管理' }));

    expect(useUi.getState().dialogs).toEqual([{ kind: 'accounts', focus: 'alice@gmail.com' }]);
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
    expect(screen.getByText(/Eligibility Check/)).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: '重连恢复' }));
    await waitFor(() => {
      expect(createSpy).toHaveBeenCalledWith(
        expect.objectContaining({ resume: 'conv-42' }),
        expect.any(Function),
      );
    });

    await user.click(screen.getByRole('button', { name: '忽略' }));
    const updated = useSessions.getState().sessions[0];
    expect(updated).toBeDefined();
    expect(updated && connectionProblemOf(updated)).toBeNull();
  });

  it('continues an ended conversation being reopened before its first status arrives', async () => {
    const bridge = installBridge();
    const session: Session = {
      id: 's-1',
      title: 'demo',
      cwd: '/Users/me/demo',
      account: 'auto:Pro',
      model: 'gemini-4-neon-high',
      resumeConversationId: 'conv-42',
      status: null,
      exitCode: null,
    };
    useSessions.setState({ sessions: [session], activeId: session.id });
    const createSpy = vi.spyOn(bridge, 'createSession');
    const user = userEvent.setup();

    render(<SessionBanner session={session} />);
    await user.click(screen.getByRole('button', { name: '继续这个对话' }));

    await waitFor(() => {
      expect(createSpy).toHaveBeenCalledWith(
        expect.objectContaining({ resume: 'conv-42' }),
        expect.any(Function),
      );
    });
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
        expect.objectContaining({ resume: 'conv-42', proxy: 'http://127.0.0.1:7890' }),
        expect.any(Function),
      );
    });
  });
});
