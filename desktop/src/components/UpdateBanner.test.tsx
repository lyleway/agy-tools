import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { DialogHost } from './DialogHost';
import { UpdateBanner } from './UpdateBanner';
import { loadPendingResume } from '../state/prefs';
import { useSessions } from '../state/sessions';
import { useUi } from '../state/ui';
import { installBridge, resetApp } from '../test/harness';
import { statusOn } from '../test/sessionStatus';

vi.mock('../terminal/managed', () => import('../test/fakeTerminal'));

const RELEASE = {
  version: '1.0.2',
  url: 'https://github.com/lyleway/agy-tools/releases/tag/v1.0.2',
  download_url: 'https://github.com/lyleway/agy-tools/releases/download/v1.0.2/Agy-Manager-macOS-arm64.tar.gz',
  sha256: '0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef',
};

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
    expect(within(dialog).getByRole('checkbox')).toBeDisabled();

    fireEvent.click(within(dialog).getByRole('button', { name: '重启并更新' }));
    await waitFor(() => {
      expect(apply).toHaveBeenCalledTimes(1);
    });
  });

  it('checks resumable sessions by default and keeps only the checked ones for the next launch', async () => {
    const bridge = installBridge({ update: RELEASE });
    const apply = vi.spyOn(bridge, 'applyUpdate').mockResolvedValue(undefined);
    const first = await useSessions.getState().start({
      account: 'auto:Pro',
      model: '',
      cwd: '/Users/me/demo',
    });
    useSessions.getState().applyStatus(first, {
      ...statusOn('alice@gmail.com'),
      conversation_id: 'conv-first',
      title: '会话一',
    });
    const second = await useSessions.getState().start({
      account: 'auto:Pro',
      model: '',
      cwd: '/Users/me/demo',
    });
    useSessions.getState().applyStatus(second, {
      ...statusOn('bob.work@gmail.com'),
      conversation_id: 'conv-second',
      title: '会话二',
    });
    useUi.getState().setUpdateState({ kind: 'ready', update: RELEASE });

    render(
      <>
        <UpdateBanner />
        <DialogHost />
      </>,
    );

    fireEvent.click(screen.getByRole('button', { name: '重启并更新' }));
    const dialog = screen.getByRole('dialog', { name: '重启并更新到 v1.0.2？' });
    const firstBox = within(dialog).getByRole('checkbox', { name: /会话一/ });
    const secondBox = within(dialog).getByRole('checkbox', { name: /会话二/ });
    expect(firstBox).toBeChecked();
    expect(secondBox).toBeChecked();

    fireEvent.click(firstBox);
    fireEvent.click(within(dialog).getByRole('button', { name: '重启并更新' }));

    await waitFor(() => {
      expect(apply).toHaveBeenCalledTimes(1);
    });
    expect(loadPendingResume()).toEqual([second]);
  });

  it('checks a conversation reopened before its first status arrives', async () => {
    const bridge = installBridge({ update: RELEASE });
    const apply = vi.spyOn(bridge, 'applyUpdate').mockResolvedValue(undefined);
    await useSessions.getState().start({
      account: 'auto:Pro',
      model: '',
      cwd: '/Users/me/demo',
      resume: 'conv-existing',
    });
    useUi.getState().setUpdateState({ kind: 'ready', update: RELEASE });

    render(
      <>
        <UpdateBanner />
        <DialogHost />
      </>,
    );

    fireEvent.click(screen.getByRole('button', { name: '重启并更新' }));
    const dialog = screen.getByRole('dialog', { name: '重启并更新到 v1.0.2？' });
    const box = within(dialog).getByRole('checkbox');
    expect(box).toBeEnabled();
    expect(box).toBeChecked();

    fireEvent.click(within(dialog).getByRole('button', { name: '重启并更新' }));
    await waitFor(() => {
      expect(apply).toHaveBeenCalledTimes(1);
    });
    expect(loadPendingResume()).toHaveLength(1);
  });

  it('shows retry and dismiss when downloading fails, with no manual download fallback', async () => {
    const bridge = installBridge({ update: RELEASE });
    const prepare = vi
      .spyOn(bridge, 'prepareUpdate')
      .mockRejectedValueOnce(new Error('网络超时'))
      .mockResolvedValueOnce('1.0.2');
    useUi.getState().setUpdateState({ kind: 'available', update: RELEASE });

    render(<UpdateBanner />);

    fireEvent.click(screen.getByRole('button', { name: '立即更新' }));
    await waitFor(() => {
      expect(screen.getByText(/更新 v1.0.2 未成功：网络超时/)).toBeInTheDocument();
    });
    expect(screen.queryByRole('button', { name: '前往下载' })).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: '稍后' })).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: '重试' }));
    await waitFor(() => {
      expect(screen.getByRole('button', { name: '重启并更新' })).toBeInTheDocument();
    });
    expect(prepare).toHaveBeenCalledTimes(2);
  });

  it.each(['available', 'downloading', 'ready'] as const)(
    'opens the release page from the %s banner',
    (kind) => {
      const bridge = installBridge({ update: RELEASE });
      const openUrl = vi.spyOn(bridge, 'openUrl');
      useUi.getState().setUpdateState({ kind, update: RELEASE });

      render(
        <>
          <UpdateBanner />
          <DialogHost />
        </>,
      );
      fireEvent.click(screen.getByRole('button', { name: '更新内容' }));

      expect(openUrl).toHaveBeenCalledWith(RELEASE.url);
      expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    },
  );

  it('offers no release link while the app is restarting to install', () => {
    installBridge({ update: RELEASE });
    useUi.getState().setUpdateState({ kind: 'restarting', update: RELEASE });

    render(<UpdateBanner />);

    expect(screen.queryByRole('button', { name: '更新内容' })).not.toBeInTheDocument();
  });
});
