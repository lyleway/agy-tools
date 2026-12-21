import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it } from 'vitest';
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
