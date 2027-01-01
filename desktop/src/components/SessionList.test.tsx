import { fireEvent, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it } from 'vitest';
import type { Session } from '../domain/types';
import { useSessions } from '../state/sessions';
import { useUi } from '../state/ui';
import { installBridge, resetApp } from '../test/harness';
import { sessionHolding } from '../test/sessionStatus';
import { SessionList } from './SessionList';
import type { SessionStatus } from '../domain/types';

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

describe('recent activity in the session list', () => {
  it('shows how long ago each session was active, or 活跃中 while working', () => {
    const now = Date.now();
    const busy = sessionHolding(14_337, { title: 'busy' });
    const busyStatus: SessionStatus = { ...(busy.status as SessionStatus), activity: 'working' };
    const fromStatus = sessionHolding(14_337, { title: 'from-status' });
    const fromStatusStatus: SessionStatus = {
      ...(fromStatus.status as SessionStatus),
      updated_at: (now - 2 * 60_000 - 20_000) / 1000,
    };
    listed(
      { ...sessionHolding(14_337, { title: 'recent' }), lastActiveAt: now - 5 * 60_000 - 20_000 },
      {
        ...sessionHolding(14_337, { title: 'older' }),
        lastActiveAt: now - 3 * 3_600_000 - 20_000,
      },
      { ...busy, status: busyStatus, lastActiveAt: now - 30_000 },
      { ...fromStatus, status: fromStatusStatus },
      sessionHolding(14_337, { title: 'legacy' }),
    );

    expect(within(row('recent')).getByText('5 分钟前')).toBeInTheDocument();
    expect(within(row('older')).getByText('3 小时前')).toBeInTheDocument();
    expect(within(row('busy')).getByText('活跃中')).toBeInTheDocument();
    const time = within(row('from-status')).getByText('2 分钟前');
    expect(time.tagName).toBe('TIME');
    expect(time).toHaveAttribute('title', expect.stringMatching(/^最近活跃：\d{4}-\d{2}-\d{2} \d{2}:\d{2}$/));
    expect(time).toHaveAttribute('dateTime');
    expect(row('legacy').querySelector('time')).toBeNull();
  });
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

describe('the session context menu', () => {
  it('replaces the webview menu and renames from it', async () => {
    const user = userEvent.setup();
    listed(sessionHolding(14_337, { title: 'demo' }));

    expect(fireEvent.contextMenu(row('demo'), { clientX: 40, clientY: 60 })).toBe(false);
    const menu = screen.getByRole('menu', { name: '会话操作' });
    await user.click(within(menu).getByRole('menuitem', { name: '重命名' }));

    expect(screen.getByRole('textbox', { name: '会话名称' })).toBeInTheDocument();
  });

  it('closes an ended session from the menu', async () => {
    const user = userEvent.setup();
    listed({ ...sessionHolding(14_337, { title: 'demo' }), exitCode: 0 });

    fireEvent.contextMenu(row('demo'));
    await user.click(screen.getByRole('menuitem', { name: '关闭会话' }));

    expect(useSessions.getState().sessions).toEqual([]);
  });

  it('opens the delete confirmation from the menu without removing the tab yet', async () => {
    const user = userEvent.setup();
    listed(sessionHolding(14_337, { title: 'demo' }));

    fireEvent.contextMenu(row('demo'));
    await user.click(screen.getByRole('menuitem', { name: '删除会话' }));

    expect(useUi.getState().dialogs).toEqual([{ kind: 'delete-session', id: 'demo' }]);
    expect(useSessions.getState().sessions).toHaveLength(1);
  });

  it('dismisses with Escape', async () => {
    const user = userEvent.setup();
    listed(sessionHolding(14_337, { title: 'demo' }));
    fireEvent.contextMenu(row('demo'));
    expect(screen.getByRole('menu', { name: '会话操作' })).toBeInTheDocument();
    await user.keyboard('{Escape}');
    expect(screen.queryByRole('menu', { name: '会话操作' })).not.toBeInTheDocument();
  });
});

describe('renaming a session in the list', () => {
  it('renames from the row action and shows the new name', async () => {
    const user = userEvent.setup();
    listed(sessionHolding(14_337, { title: 'demo' }));

    await user.click(screen.getByRole('button', { name: '重命名会话 demo' }));
    const input = screen.getByRole('textbox', { name: '会话名称' });
    expect(input).toHaveValue('demo');
    await user.clear(input);
    await user.type(input, '登录排查{Enter}');

    expect(screen.queryByRole('textbox', { name: '会话名称' })).not.toBeInTheDocument();
    expect(screen.getByText('登录排查')).toBeInTheDocument();
    expect(useSessions.getState().sessions[0]).toMatchObject({
      title: '登录排查',
      customTitle: '登录排查',
    });
  });

  it('saves when the field loses focus', async () => {
    const user = userEvent.setup();
    listed(sessionHolding(14_337, { title: 'demo' }));

    await user.click(screen.getByRole('button', { name: '重命名会话 demo' }));
    const input = screen.getByRole('textbox', { name: '会话名称' });
    await user.clear(input);
    await user.type(input, '登录排查');
    await user.tab();

    expect(screen.queryByRole('textbox', { name: '会话名称' })).not.toBeInTheDocument();
    expect(screen.getByText('登录排查')).toBeInTheDocument();
    expect(useSessions.getState().sessions[0]).toMatchObject({
      title: '登录排查',
      customTitle: '登录排查',
    });
  });

  it('enters rename on a double-click and cancels with Escape', async () => {
    const user = userEvent.setup();
    listed(sessionHolding(14_337, { title: 'demo' }));

    await user.dblClick(screen.getByText('demo'));
    const input = screen.getByRole('textbox', { name: '会话名称' });
    await user.clear(input);
    await user.type(input, '临时{Escape}');

    expect(screen.queryByRole('textbox', { name: '会话名称' })).not.toBeInTheDocument();
    expect(screen.getByText('demo')).toBeInTheDocument();
    expect(useSessions.getState().sessions[0]?.customTitle).toBeUndefined();
  });

  it('returns to the automatic title when the name is cleared', async () => {
    const user = userEvent.setup();
    const base = sessionHolding(14_337, { title: 'demo' });
    listed({ ...base, id: 'demo', customTitle: '登录排查', title: '登录排查' });

    await user.click(screen.getByRole('button', { name: '重命名会话 登录排查' }));
    const input = screen.getByRole('textbox', { name: '会话名称' });
    expect(input).toHaveValue('登录排查');
    await user.clear(input);
    await user.type(input, '{Enter}');

    expect(screen.getByText('demo')).toBeInTheDocument();
    expect(useSessions.getState().sessions[0]?.customTitle).toBeUndefined();
  });
});
