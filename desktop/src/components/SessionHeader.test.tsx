import { render, screen } from '@testing-library/react';
import { beforeEach, describe, expect, it } from 'vitest';
import type { Session, SessionActivity } from '../domain/types';
import { resetApp } from '../test/harness';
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
  it('offers a new account while the session is not in the middle of a turn', () => {
    for (const activity of ['idle', 'error'] as const) {
      const { unmount } = render(<SessionHeader session={runningSession(activity)} />);
      expect(screen.getByRole('button', { name: /自动轮换/ })).toHaveAttribute(
        'title',
        '换个账号继续（将重开终端）',
      );
      unmount();
    }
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

  it('shows the state of the session beside its title', () => {
    render(<SessionHeader session={runningSession('confirm')} />);
    expect(screen.getByText('待确认')).toBeInTheDocument();
  });
});
