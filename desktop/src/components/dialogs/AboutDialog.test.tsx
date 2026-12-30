import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { App } from '../../App';
import type { AgyCliVersion } from '../../domain/updateCheck';
import { CURRENT_VERSION } from '../../domain/updateCheck';
import { installBridge, resetApp } from '../../test/harness';

vi.mock('../../terminal/managed', () => import('../../test/fakeTerminal'));

beforeEach(() => {
  resetApp();
});

async function openAbout() {
  render(<App />);
  const entry = await screen.findByRole('button', { name: '关于 Agy 管家' });
  const user = userEvent.setup();
  await user.click(entry);
  const dialog = await screen.findByRole('dialog', { name: '关于 Agy 管家' });
  return { dialog, user };
}

const outdated = (autoUpdateEnabled: boolean): AgyCliVersion => ({
  agy_installed: true,
  installed_version: '1.5.25',
  latest_version: '1.5.26',
  auto_update_enabled: autoUpdateEnabled,
  update_available: true,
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

  it('shows the newest agy CLI as up to date', async () => {
    installBridge();
    const { dialog } = await openAbout();
    expect(await within(dialog).findByText('v1.5.25')).toBeInTheDocument();
    expect(within(dialog).getByText('已是最新')).toBeInTheDocument();
    expect(within(dialog).queryByRole('button', { name: /复制更新命令/ })).not.toBeInTheDocument();
  });

  it('prompts a manual agy update and copies the command when agy will not update itself', async () => {
    installBridge({ agyVersion: outdated(false) });
    const writeText = vi.spyOn(navigator.clipboard, 'writeText').mockResolvedValue(undefined);
    const { dialog, user } = await openAbout();

    expect(await within(dialog).findByText('v1.5.25')).toBeInTheDocument();
    expect(within(dialog).getByText('有新版 v1.5.26')).toBeInTheDocument();
    expect(within(dialog).getByText(/请在终端运行更新命令/)).toBeInTheDocument();
    expect(within(dialog).getByText('agy update')).toBeInTheDocument();

    await user.click(within(dialog).getByRole('button', { name: /复制更新命令/ }));
    expect(writeText).toHaveBeenCalledWith('agy update');
    expect(await screen.findByText('已复制更新命令')).toBeInTheDocument();
  });

  it('says agy updates itself instead of asking for a manual update', async () => {
    installBridge({ agyVersion: outdated(true) });
    const { dialog } = await openAbout();

    expect(await within(dialog).findByText(/将自行更新到该版本/)).toBeInTheDocument();
    expect(within(dialog).getByText('有新版 v1.5.26')).toBeInTheDocument();
    expect(within(dialog).queryByRole('button', { name: /复制更新命令/ })).not.toBeInTheDocument();
  });

  it('claims neither a newer version nor being the newest when installed is ahead of the manifest', async () => {
    installBridge({
      agyVersion: {
        agy_installed: true,
        installed_version: '1.5.30',
        latest_version: '1.5.26',
        auto_update_enabled: true,
        update_available: false,
      },
    });
    const { dialog } = await openAbout();

    expect(await within(dialog).findByText('v1.5.30')).toBeInTheDocument();
    expect(within(dialog).queryByText('已是最新')).not.toBeInTheDocument();
    expect(within(dialog).queryByText(/有新版/)).not.toBeInTheDocument();
    expect(within(dialog).queryByText(/有新版本/)).not.toBeInTheDocument();
  });

  it('shows the installed version without claiming it is the newest when the latest is unknown', async () => {
    installBridge({
      agyVersion: {
        agy_installed: true,
        installed_version: '1.5.25',
        latest_version: null,
        auto_update_enabled: true,
        update_available: null,
      },
    });
    const { dialog } = await openAbout();

    expect(await within(dialog).findByText('v1.5.25')).toBeInTheDocument();
    expect(within(dialog).getByText(/暂时无法检查最新版本/)).toBeInTheDocument();
    expect(within(dialog).queryByText('已是最新')).not.toBeInTheDocument();
  });

  it('reports a failed version check', async () => {
    const bridge = installBridge();
    vi.spyOn(bridge, 'agyVersion').mockRejectedValue(new Error('boom'));
    const { dialog } = await openAbout();

    expect(await within(dialog).findByText(/检查官方 agy CLI 版本失败/)).toBeInTheDocument();
    expect(within(dialog).getByText('检查失败')).toBeInTheDocument();
  });

  it('checks again on request and then shows the result', async () => {
    const bridge = installBridge();
    const check = vi
      .spyOn(bridge, 'agyVersion')
      .mockRejectedValueOnce(new Error('boom'))
      .mockResolvedValue({
        agy_installed: true,
        installed_version: '1.5.26',
        latest_version: '1.5.26',
        auto_update_enabled: true,
        update_available: false,
      });
    const { dialog, user } = await openAbout();

    expect(await within(dialog).findByText('检查失败')).toBeInTheDocument();
    await user.click(within(dialog).getByRole('button', { name: /重新检查/ }));
    expect(await within(dialog).findByText('v1.5.26')).toBeInTheDocument();
    expect(within(dialog).getByText('已是最新')).toBeInTheDocument();
    expect(check).toHaveBeenCalledTimes(2);
  });

  it('says agy is not installed when the core found none', async () => {
    installBridge({
      agyVersion: {
        agy_installed: false,
        installed_version: null,
        latest_version: null,
        auto_update_enabled: false,
        update_available: null,
      },
    });
    const { dialog } = await openAbout();

    expect(await within(dialog).findByText('未安装')).toBeInTheDocument();
    expect(within(dialog).getByText(/请先安装官方 CLI/)).toBeInTheDocument();
  });

  it('says the update command could not be copied when the clipboard refuses', async () => {
    installBridge({ agyVersion: outdated(false) });
    vi.spyOn(navigator.clipboard, 'writeText').mockRejectedValue(new Error('denied'));
    const { dialog, user } = await openAbout();

    await within(dialog).findByText('v1.5.25');
    await user.click(within(dialog).getByRole('button', { name: /复制更新命令/ }));
    expect(await screen.findByText('未能复制更新命令')).toBeInTheDocument();
  });

  it('checks for an app update by hand and shows the banner when one is out', async () => {
    installBridge({
      update: {
        version: '9.9.9',
        url: 'https://github.com/lyleway/agy-tools/releases/tag/v9.9.9',
        download_url: 'https://example.test/app.tar.gz',
        sha256: '0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef',
      },
    });
    const { dialog, user } = await openAbout();

    await user.click(within(dialog).getByRole('button', { name: '检查更新' }));

    expect(await screen.findByText('发现新版本 v9.9.9')).toBeInTheDocument();
  });

  it('says the app is up to date when the manual check finds nothing', async () => {
    installBridge();
    const { dialog, user } = await openAbout();

    await user.click(within(dialog).getByRole('button', { name: '检查更新' }));

    expect(await screen.findByText(`已是最新版本 v${CURRENT_VERSION}`)).toBeInTheDocument();
  });
});
