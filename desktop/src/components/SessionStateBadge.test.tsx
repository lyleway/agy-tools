import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import type { Session, SessionActivity } from '../domain/types';
import { SessionStateBadge } from './SessionStateBadge';

function runningSession(activity: SessionActivity, subagents = 0): Session {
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
      conversation_id: 'conv-1',
      activity,
      subagents,
      message: '',
      updated_at: 0,
    },
  };
}

describe('SessionStateBadge', () => {
  it('shows nothing for a session that is idle, starting or stopped', () => {
    for (const activity of ['idle', 'starting'] as const) {
      const { container } = render(<SessionStateBadge session={runningSession(activity)} />);
      expect(container).toBeEmptyDOMElement();
    }
    const ended = { ...runningSession('working'), exitCode: 0 };
    const { container } = render(<SessionStateBadge session={ended} />);
    expect(container).toBeEmptyDOMElement();
  });

  it('moves bars and says so while the agent works, in the header but not in the list', () => {
    const { container, rerender } = render(<SessionStateBadge session={runningSession('working')} />);
    expect(container.querySelector('.wave-bars')).not.toBeNull();
    expect(screen.getByText('运行中')).toBeInTheDocument();

    rerender(<SessionStateBadge session={runningSession('working')} compact />);
    expect(container.querySelector('.wave-bars')).not.toBeNull();
    expect(screen.queryByText('运行中')).not.toBeInTheDocument();
    expect(screen.getByRole('status', { name: '运行中' })).toBeInTheDocument();
  });

  it('counts the subagents that run', () => {
    render(<SessionStateBadge session={runningSession('subagent', 3)} />);
    expect(screen.getByText('子代理 ×3 运行中')).toBeInTheDocument();
  });

  it('names what a session waits for or failed at, in both places', () => {
    const named: [SessionActivity, string, string][] = [
      ['confirm', '待确认', 'attention'],
      ['input', '待输入', 'attention'],
      ['review', '待评审', 'attention'],
      ['error', '出错', 'danger'],
    ];
    for (const [activity, label, tone] of named) {
      for (const compact of [false, true]) {
        const { container, unmount } = render(
          <SessionStateBadge session={runningSession(activity)} compact={compact} />,
        );
        // A dot alone does not say what is wanted, so the word stays in the list too.
        expect(screen.getByText(label)).toBeInTheDocument();
        expect(container.querySelector('.dot')).not.toBeNull();
        expect(container.querySelector('.wave-bars')).toBeNull();
        expect(container.querySelector(`.session-state--${tone}`)).not.toBeNull();
        expect(container.querySelector('[data-state]')).toHaveAttribute('data-state', activity);
        unmount();
      }
    }
  });
});
