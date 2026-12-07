import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { DialogHost } from './DialogHost';
import { UpdateBanner } from './UpdateBanner';
import { useSessions } from '../state/sessions';
import { useUi } from '../state/ui';
import { installBridge, resetApp } from '../test/harness';

vi.mock('../terminal/managed', () => import('../test/fakeTerminal'));

const RELEASE = {
  version: '1.0.2',
  url: 'https://github.com/lyleway/agy-tools/releases/tag/v1.0.2',
  download_url: 'https://github.com/lyleway/agy-tools/releases/download/v1.0.2/Agy-Manager-macOS-arm64.tar.gz',
};
const RELEASE_WITH_NOTES = { ...RELEASE, notes: '### 本次更新\n- 额度更准确' };

describe('UpdateBanner', () => {
  beforeEach(() => {
    resetApp();
  });

  afterEach(() => {
    cleanup();
  });

  it('downloads and restarts immediately when no sessions are running', async () => {
    const bridge = installBridge({ update: RELEASE });
    let resolvePrepare!: (version: string) => void;
    const prepare = vi.spyOn(bridge, 'prepareUpdate').mockImplementation(
      () =>
        new Promise<string>((resolve) => {
          resolvePrepare = resolve;
        }),
    );
    const apply = vi.spyOn(bridge, 'applyUpdate').mockResolvedValue(undefined);
    useUi.getState().setUpdateState({ kind: 'available', update: RELEASE });

    render(
      <>
        <UpdateBanner />
        <DialogHost />
      </>,
    );

    fireEvent.click(screen.getByRole('button', { name: '立即更新' }));
    expect(prepare).toHaveBeenCalledWith(RELEASE);
    expect(screen.getByRole('button', { name: '下载中…' })).toBeDisabled();

    resolvePrepare('1.0.2');
    await waitFor(() => {
      expect(screen.getByRole('button', { name: '重启并更新' })).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole('button', { name: '重启并更新' }));
    await waitFor(() => {
      expect(apply).toHaveBeenCalledTimes(1);
    });
  });

  it('asks for confirmation before restarting while sessions are live', async () => {
    const bridge = installBridge({ update: RELEASE });
    const apply = vi.spyOn(bridge, 'applyUpdate').mockResolvedValue(undefined);
    await useSessions.getState().start({ account: 'auto:Pro', model: '', cwd: '/Users/me/demo' });
    useUi.getState().setUpdateState({ kind: 'ready', update: RELEASE });

    render(
      <>
        <UpdateBanner />
        <DialogHost />
      </>,
    );

    fireEvent.click(screen.getByRole('button', { name: '重启并更新' }));
    expect(apply).not.toHaveBeenCalled();
    const dialog = screen.getByRole('dialog', { name: '重启并更新到 v1.0.2？' });
    expect(dialog).toBeInTheDocument();
    expect(screen.getByText(/还有 1 个会话正在运行/)).toBeInTheDocument();

    fireEvent.click(within(dialog).getByRole('button', { name: '重启并更新' }));
    await waitFor(() => {
      expect(apply).toHaveBeenCalledTimes(1);
    });
  });

  it('shows retry and release link when downloading fails, or fallback when asset is missing', async () => {
    const bridge = installBridge({ update: RELEASE });
    const prepare = vi
      .spyOn(bridge, 'prepareUpdate')
      .mockRejectedValueOnce(new Error('网络超时'))
      .mockResolvedValueOnce('1.0.2');
    const openUrl = vi.spyOn(bridge, 'openUrl');
    useUi.getState().setUpdateState({ kind: 'available', update: RELEASE });

    render(<UpdateBanner />);

    fireEvent.click(screen.getByRole('button', { name: '立即更新' }));
    await waitFor(() => {
      expect(screen.getByText(/更新 v1.0.2 未成功：网络超时/)).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole('button', { name: '前往下载' }));
    expect(openUrl).toHaveBeenCalledWith(RELEASE.url);

    fireEvent.click(screen.getByRole('button', { name: '重试' }));
    await waitFor(() => {
      expect(screen.getByRole('button', { name: '重启并更新' })).toBeInTheDocument();
    });
    expect(prepare).toHaveBeenCalledTimes(2);
  });

  it.each(['available', 'downloading', 'ready'] as const)(
    'shows what the new version changes in the app from the %s banner',
    (kind) => {
      const bridge = installBridge({ update: RELEASE_WITH_NOTES });
      const openUrl = vi.spyOn(bridge, 'openUrl');
      useUi.getState().setUpdateState({ kind, update: RELEASE_WITH_NOTES });

      render(
        <>
          <UpdateBanner />
          <DialogHost />
        </>,
      );
      fireEvent.click(screen.getByRole('button', { name: '更新内容' }));

      const dialog = screen.getByRole('dialog', { name: 'v1.0.2 更新内容' });
      expect(within(dialog).getByText('额度更准确')).toBeInTheDocument();
      expect(openUrl).not.toHaveBeenCalled();
    },
  );

  it('opens the release page when the release has no notes to show', () => {
    const bridge = installBridge({ update: RELEASE });
    const openUrl = vi.spyOn(bridge, 'openUrl');
    useUi.getState().setUpdateState({ kind: 'available', update: RELEASE });

    render(
      <>
        <UpdateBanner />
        <DialogHost />
      </>,
    );
    fireEvent.click(screen.getByRole('button', { name: '更新内容' }));

    expect(openUrl).toHaveBeenCalledWith(RELEASE.url);
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });

  it('offers no notes while the app is restarting to install', () => {
    installBridge({ update: RELEASE_WITH_NOTES });
    useUi.getState().setUpdateState({ kind: 'restarting', update: RELEASE_WITH_NOTES });

    render(<UpdateBanner />);

    expect(screen.queryByRole('button', { name: '更新内容' })).not.toBeInTheDocument();
  });
});
