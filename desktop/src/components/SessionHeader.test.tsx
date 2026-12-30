import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it } from 'vitest';
import type { Session, SessionActivity } from '../domain/types';
import { resetApp } from '../test/harness';
import { sessionHolding } from '../test/sessionStatus';
import { SessionHeader } from './SessionHeader';

function runningSession(activity: SessionActivity, conversationId = 'conv-1'): Session {
  return {
    id: 's-1',
    title: 'demo',
    cwd: '/Users/me/demo',
    account: 'auto:Pro',
    model: '',
    status: {
      mode: 'auto',
      model: '',
      account: 'alice@gmail.com',
      state: 'running',
      conversation_id: conversationId,
      activity,
      message: '',
      updated_at: 0,
    },
  };
}

beforeEach(() => {
  resetApp();
});

describe('SessionHeader account chip', () => {
  it('offers a new account in place while the session is not in the middle of a turn', () => {
    for (const activity of ['idle', 'error'] as const) {
      const { unmount } = render(<SessionHeader session={runningSession(activity)} />);
      expect(screen.getByRole('button', { name: /自动轮换/ })).toHaveAttribute(
        'title',
        '换个账号（原地续接，不重开终端）',
      );
      unmount();
    }
  });

  it('reattaches an ended conversation by reopening the terminal', () => {
    render(<SessionHeader session={{ ...runningSession('idle'), exitCode: 0 }} />);
    expect(screen.getByRole('button', { name: /自动轮换/ })).toHaveAttribute(
      'title',
      '换个账号继续（将重开终端）',
    );
  });

  it('holds the account while a reply is under way', () => {
    for (const activity of ['working', 'subagent'] as const) {
      const { unmount } = render(<SessionHeader session={runningSession(activity)} />);
      expect(screen.queryByRole('button', { name: /自动轮换/ })).not.toBeInTheDocument();
      expect(screen.getByTitle('回复进行中，完成后可换号')).toBeInTheDocument();
      unmount();
    }
  });

  it('holds it while the session waits for the user, and says why', () => {
    for (const activity of ['confirm', 'input', 'review'] as const) {
      const { unmount } = render(<SessionHeader session={runningSession(activity)} />);
      expect(screen.queryByRole('button', { name: /自动轮换/ })).not.toBeInTheDocument();
      expect(screen.getByTitle('会话在等你处理，处理完可换号')).toBeInTheDocument();
      unmount();
    }
  });

  it('holds it before the conversation has begun', () => {
    render(<SessionHeader session={runningSession('idle', '')} />);
    expect(screen.getByTitle('对话尚未开始，暂不可换号')).toBeInTheDocument();
  });

  it('knows the conversation of a session reopened before its first status arrives', () => {
    const session: Session = {
      id: 's-1',
      title: 'demo',
      cwd: '/Users/me/demo',
      account: 'auto:Pro',
      model: '',
      resumeConversationId: 'conv-1',
      status: null,
    };
    render(<SessionHeader session={session} />);
    expect(screen.getByRole('button', { name: /自动轮换/ })).toHaveAttribute(
      'title',
      '换个账号（原地续接，不重开终端）',
    );
  });

  it('shows the state of the session beside its title', () => {
    render(<SessionHeader session={runningSession('confirm')} />);
    expect(screen.getByText('待确认')).toBeInTheDocument();
  });
});

describe('SessionHeader context chip', () => {
  const chip = { name: /^上下文已用/ };

  it('leads the chips with the context of a running session', () => {
    render(<SessionHeader session={sessionHolding(358_400)} />);
    const chips = screen.getByRole('button', chip).closest('.session-header__chips');
    expect(chips?.firstElementChild).toContainElement(screen.getByRole('button', chip));
    expect(screen.getByRole('button', chip)).toHaveTextContent('70%');
  });

  it('is left out until agy has said the length, and once the session is not running', () => {
    const { unmount } = render(<SessionHeader session={runningSession('idle')} />);
    expect(screen.queryByRole('button', chip)).not.toBeInTheDocument();
    unmount();

    for (const state of ['switching', 'exhausted', 'failed'] as const) {
      const { unmount: leave } = render(<SessionHeader session={sessionHolding(14_337, { state })} />);
      expect(screen.queryByRole('button', chip), state).not.toBeInTheDocument();
      leave();
    }
  });

  it('shuts its card when the header turns to another session', async () => {
    const user = userEvent.setup();
    const { rerender } = render(<SessionHeader session={sessionHolding(14_337, { title: 'one' })} />);
    await user.click(screen.getByRole('button', chip));
    expect(screen.getByRole('dialog')).toBeInTheDocument();

    rerender(<SessionHeader session={sessionHolding(358_400, { title: 'two' })} />);
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(screen.getByRole('button', chip)).toHaveTextContent('70%');
  });
});
