import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { App } from '../../App';
import { CURRENT_VERSION } from '../../domain/updateCheck';
import { installBridge, resetApp } from '../../test/harness';

vi.mock('../../terminal/managed', () => import('../../test/fakeTerminal'));

beforeEach(() => {
  resetApp();
});

describe('AboutDialog', () => {
  it('opens from the sidebar footer and opens GitHub and X links in browser', async () => {
    const bridge = installBridge();
    const openUrl = vi.spyOn(bridge, 'openUrl');
    const user = userEvent.setup();
    render(<App />);

    const entry = await screen.findByRole('button', { name: '关于 Agy 管家' });
    expect(entry).toHaveTextContent(`v${CURRENT_VERSION}`);
    expect(entry).toHaveTextContent('by Lyleway');

    await user.click(entry);
    const dialog = await screen.findByRole('dialog', { name: '关于 Agy 管家' });
    expect(within(dialog).getByText(`v${CURRENT_VERSION}`)).toBeInTheDocument();
    expect(within(dialog).getByText('Lyleway')).toBeInTheDocument();
    expect(within(dialog).getByText('MIT License')).toBeInTheDocument();

    await user.click(within(dialog).getByRole('button', { name: /lyleway\/agy-tools/ }));
    expect(openUrl).toHaveBeenCalledWith('https://github.com/lyleway/agy-tools');

    await user.click(within(dialog).getByRole('button', { name: /@lylewayio/ }));
    expect(openUrl).toHaveBeenCalledWith('https://x.com/lylewayio');

    await user.click(within(dialog).getByRole('button', { name: '完成' }));
    await waitFor(() => {
      expect(screen.queryByRole('dialog', { name: '关于 Agy 管家' })).not.toBeInTheDocument();
    });
  });
});
