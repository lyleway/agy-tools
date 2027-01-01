import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { useSessions } from '../../state/sessions';
import { useUi } from '../../state/ui';
import { installBridge, resetApp } from '../../test/harness';
import { sessionHolding } from '../../test/sessionStatus';
import { DialogHost } from '../DialogHost';

function openDelete() {
  useSessions.setState({
    sessions: [sessionHolding(14_337, { title: 'demo' })],
    activeId: 'demo',
  });
  useUi.getState().open({ kind: 'delete-session', id: 'demo' });
  render(<DialogHost />);
}

beforeEach(() => {
  resetApp();
});

describe('DeleteSessionDialog', () => {
  it('deletes the conversation and removes the tab after confirmation', async () => {
    const bridge = installBridge();
    const remove = vi.spyOn(bridge, 'deleteSession');
    const user = userEvent.setup();
    openDelete();

    await user.click(screen.getByRole('button', { name: '删除会话' }));

    await waitFor(() => {
      expect(useSessions.getState().sessions).toEqual([]);
    });
    expect(remove).toHaveBeenCalledWith('demo', 'c1');
    expect(useUi.getState().dialogs).toEqual([]);
    expect(useUi.getState().toasts.map((toast) => toast.message)).toContain(
      '已删除会话及其本地记录',
    );
  });

  it('keeps the tab and dialog when deletion fails', async () => {
    const bridge = installBridge();
    vi.spyOn(bridge, 'deleteSession').mockRejectedValueOnce(new Error('磁盘暂时无法写入'));
    const user = userEvent.setup();
    openDelete();

    await user.click(screen.getByRole('button', { name: '删除会话' }));

    await waitFor(() => {
      expect(useUi.getState().toasts.map((toast) => toast.message)).toContain('磁盘暂时无法写入');
    });
    expect(useSessions.getState().sessions).toHaveLength(1);
    expect(useUi.getState().dialogs).toEqual([{ kind: 'delete-session', id: 'demo' }]);
  });
});
