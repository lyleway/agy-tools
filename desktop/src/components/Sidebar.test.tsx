import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { installBridge, pretendToBeOnMac, resetApp } from '../test/harness';
import { useUi } from '../state/ui';
import { Sidebar } from './Sidebar';

beforeEach(() => {
  resetApp();
  installBridge();
});

describe('the terminal settings in the sidebar', () => {
  it('open from the foot of the sidebar on a Mac', async () => {
    pretendToBeOnMac();
    render(<Sidebar />);

    await userEvent.setup().click(screen.getByRole('button', { name: '终端设置' }));

    expect(useUi.getState().dialogs).toEqual([{ kind: 'terminal' }]);
  });

  it('are not offered where there are no terminal commands to set up', () => {
    render(<Sidebar />);

    expect(screen.queryByRole('button', { name: '终端设置' })).toBeNull();
    expect(screen.getByRole('button', { name: '关于 Agy 管家' })).toBeInTheDocument();
  });
});

describe('the usage panel in the sidebar', () => {
  it('opens from the foot of the sidebar on a Mac and starts reading the numbers', async () => {
    pretendToBeOnMac();
    const asked = vi.spyOn(installBridge(), 'usage');
    render(<Sidebar />);

    await userEvent.setup().click(screen.getByRole('button', { name: '用量统计' }));

    expect(useUi.getState().dialogs).toEqual([{ kind: 'usage' }]);
    expect(asked).toHaveBeenCalledTimes(1);
  });

  it('is not offered where agy keeps no usage records of the kind it reads', () => {
    render(<Sidebar />);

    expect(screen.queryByRole('button', { name: '用量统计' })).toBeNull();
  });
});
