import { render, screen, within } from '@testing-library/react';
import { beforeEach, describe, expect, it } from 'vitest';
import type { Session } from '../domain/types';
import { useSessions } from '../state/sessions';
import { installBridge, resetApp } from '../test/harness';
import { sessionHolding } from '../test/sessionStatus';
import { SessionList } from './SessionList';

function listed(...sessions: Session[]) {
  useSessions.setState({ sessions, activeId: sessions[0]?.id ?? null });
  render(<SessionList />);
}

function row(title: string): HTMLElement {
  const item = screen.getByText(title).closest('li');
  if (item === null) throw new Error(`no row for ${title}`);
  return item;
}

beforeEach(() => {
  resetApp();
  installBridge();
});

describe('the context ring in the session list', () => {
  it('shows only once the context asks for attention', () => {
    listed(
      sessionHolding(14_337, { title: 'roomy' }),
      sessionHolding(358_400, { title: 'watch' }),
      sessionHolding(460_800, { title: 'full' }),
      sessionHolding(558_000, { title: 'over' }),
    );
    expect(within(row('roomy')).queryByRole('img')).not.toBeInTheDocument();
    for (const [title, percent] of [['watch', 70], ['full', 90], ['over', 109]] as const) {
      const shown = within(row(title)).getByRole('img', { name: `上下文已用 ${percent}%` });
      expect(shown).toHaveAttribute('title', `上下文已用 ${percent}%`);
    }
  });

  it('is left out for a session that is not running', () => {
    listed(sessionHolding(460_800, { state: 'failed' }));
    expect(screen.queryByRole('img')).not.toBeInTheDocument();
  });
});
