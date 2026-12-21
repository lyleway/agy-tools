import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import type { MockOptions } from '../../bridge/mock-types';
import { useProxy } from '../../state/proxy';
import { useUi } from '../../state/ui';
import { installBridge, resetApp } from '../../test/harness';
import { ProxyBar } from './ProxyBar';

beforeEach(() => {
  resetApp();
});

function show(options: MockOptions = {}, props: Parameters<typeof ProxyBar>[0] = {}) {
  const bridge = installBridge(options);
  render(<ProxyBar {...props} />);
  return { bridge, user: userEvent.setup() };
}

const toasts = () => useUi.getState().toasts.map((toast) => toast.message);
const urlBox = () => screen.getByRole('textbox', { name: '代理地址' });
const hostsBox = () => screen.getByRole('textbox', { name: /这些地址直连/ });
const mode = (name: RegExp) => screen.getByRole('radio', { name });
const apply = () => screen.getByRole('button', { name: '应用' });

describe('how the network proxy is shown', () => {
  it('says sessions follow the system network environment while it is off', async () => {
    show();

    expect(await screen.findByText('跟随系统网络环境')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: '设置代理' })).toBeInTheDocument();
  });

  it('shows the address of a manual proxy without its credentials', async () => {
    show({ proxy: { mode: 'manual', url: 'socks5h://alice:secret@127.0.0.1:1080' } });

    expect(await screen.findByText('socks5h://127.0.0.1:1080')).toBeInTheDocument();
    expect(screen.queryByText(/secret/)).toBeNull();
    expect(screen.getByRole('button', { name: '修改' })).toBeInTheDocument();
  });

  it('shows what the automatic search found', async () => {
    show({ proxy: { mode: 'auto' }, proxyFound: 'http://127.0.0.1:7897' });

    expect(await screen.findByText('自动识别 · 127.0.0.1:7897')).toBeInTheDocument();
  });

  it('says what to check when the search found nothing', async () => {
    show({ proxy: { mode: 'auto' } });

    expect(await screen.findByText('自动识别 · 没有找到代理')).toHaveClass('is-trouble');
    expect(screen.getByText('没有找到可用的代理，请确认代理软件已经开启，或改用手动设置')).toBeInTheDocument();
  });

  it('says that the terminal environment’s proxy goes first', async () => {
    show({ proxy: { mode: 'manual', url: 'http://127.0.0.1:7890' }, proxyEnvironment: 'http://proxy.corp:3128' });

    expect(await screen.findByText('沿用终端环境里的代理 proxy.corp:3128')).toBeInTheDocument();
    expect(screen.getByText(/环境变量已指定代理 http:\/\/proxy\.corp:3128，它会优先于这里的设置/)).toBeInTheDocument();
  });

  it('says it is reading until the answer comes, and why it could not when it fails', async () => {
    const bridge = installBridge();
    vi.spyOn(bridge, 'proxyStatus')
      .mockRejectedValueOnce(new Error('找不到 Agy 核心组件，请重新安装应用'));
    render(<ProxyBar />);
    const user = userEvent.setup();

    expect(screen.getByText('正在读取…')).toBeInTheDocument();
    expect(await screen.findByText('没能读取：找不到 Agy 核心组件，请重新安装应用')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: '重试' }));

    expect(await screen.findByText('跟随系统网络环境')).toBeInTheDocument();
  });
});

describe('when the bar appears again', () => {
  it('reads the setting afresh, and shows what it was meanwhile until the answer comes', async () => {
    const bridge = installBridge({ proxy: { mode: 'auto' }, proxyFound: 'http://127.0.0.1:7897' });
    useProxy.setState({
      status: { mode: 'auto', url: '', bypass: ['.local'], effective: null, warning: '没有找到可用的代理，请确认代理软件已经开启，或改用手动设置' },
    });

    render(<ProxyBar />);

    expect(screen.getByText('自动识别 · 没有找到代理')).toBeInTheDocument();
    expect(await screen.findByText('自动识别 · 127.0.0.1:7897')).toBeInTheDocument();
    expect(bridge.controls.proxy().mode).toBe('auto');
  });
});

describe('choosing a proxy', () => {
  it('takes a manual address, checks it, saves it, and shows the result', async () => {
    const { bridge, user } = show();
    await user.click(await screen.findByRole('button', { name: '设置代理' }));

    await user.click(mode(/手动指定/));
    expect(apply()).toBeDisabled();
    expect(screen.queryByRole('alert')).toBeNull();

    await user.type(urlBox(), 'ftp://127.0.0.1:21');
    expect(screen.getByRole('alert')).toHaveTextContent('仅支持 http、https、socks5 或 socks5h 代理');
    expect(apply()).toBeDisabled();

    await user.clear(urlBox());
    await user.type(urlBox(), '127.0.0.1:7890');
    await user.click(apply());

    await waitFor(() => {
      expect(bridge.controls.proxy()).toMatchObject({ mode: 'manual', url: 'http://127.0.0.1:7890' });
    });
    expect(await screen.findByText('127.0.0.1:7890')).toBeInTheDocument();
    expect(toasts()).toEqual(['已保存网络代理']);
    expect(screen.queryByRole('radio')).toBeNull();
  });

  it('asks for an address only in the manual mode', async () => {
    const { user } = show();
    await user.click(await screen.findByRole('button', { name: '设置代理' }));

    expect(screen.queryByRole('textbox', { name: '代理地址' })).toBeNull();
    await user.click(mode(/手动指定/));
    expect(urlBox()).toBeInTheDocument();
    await user.click(mode(/自动识别/));
    expect(screen.queryByRole('textbox', { name: '代理地址' })).toBeNull();
  });

  it('takes the hosts that skip the proxy in the modes that have one, not while it is off', async () => {
    const { bridge, user } = show({ proxy: { mode: 'auto' }, proxyFound: 'http://127.0.0.1:7897' });
    await user.click(await screen.findByRole('button', { name: '修改' }));

    expect(hostsBox()).toHaveValue('.local');
    await user.clear(hostsBox());
    await user.type(hostsBox(), '.corp.com, 10.0.0.0/8');
    await user.click(apply());

    await waitFor(() => {
      expect(bridge.controls.proxy().bypass).toEqual(['.corp.com', '10.0.0.0/8']);
    });

    await user.click(await screen.findByRole('button', { name: '修改' }));
    await user.click(mode(/不使用/));
    expect(screen.queryByRole('textbox', { name: /这些地址直连/ })).toBeNull();
  });

  it('turns it off again and keeps the address for the next time', async () => {
    const { bridge, user } = show({ proxy: { mode: 'manual', url: 'http://127.0.0.1:7890' } });
    await user.click(await screen.findByRole('button', { name: '修改' }));

    await user.click(mode(/不使用/));
    await user.click(apply());

    await waitFor(() => {
      expect(bridge.controls.proxy()).toMatchObject({ mode: 'off', url: 'http://127.0.0.1:7890' });
    });
    expect(await screen.findByText('跟随系统网络环境')).toBeInTheDocument();
  });

  it('says what went wrong and stays open with what was typed when the core refuses', async () => {
    const { user } = show({ proxy: { mode: 'auto' } });
    await user.click(await screen.findByRole('button', { name: '修改' }));

    await user.clear(hostsBox());
    await user.type(hostsBox(), 'ok.com, bad host!');
    await user.click(apply());

    await waitFor(() => {
      expect(toasts()[0]).toContain('直连名单里的“host!”写法不对');
    });
    expect(hostsBox()).toHaveValue('ok.com, bad host!');
    expect(apply()).toBeEnabled();
  });

  it('goes back without saving anything when cancelled', async () => {
    const { bridge, user } = show();
    await user.click(await screen.findByRole('button', { name: '设置代理' }));
    await user.click(mode(/自动识别/));

    await user.click(screen.getByRole('button', { name: '取消' }));

    expect(bridge.controls.proxy().mode).toBe('off');
    expect(screen.getByText('跟随系统网络环境')).toBeInTheDocument();
  });

  it('can be the whole of its place, with the reason for it, and then has nothing to go back to', async () => {
    show({}, { startExpanded: true, hint: '未开启 TUN 模式时，可先设置网络代理再添加账号' });

    expect(await screen.findByText('未开启 TUN 模式时，可先设置网络代理再添加账号')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: '取消' })).toBeNull();
    const group = screen.getByRole('radiogroup', { name: '网络代理' });
    expect(within(group).getAllByRole('radio')).toHaveLength(3);
  });

  it('cannot be applied twice while the first is being saved', async () => {
    const { bridge, user } = show();
    vi.spyOn(bridge, 'proxySet').mockReturnValue(new Promise(() => undefined));
    await user.click(await screen.findByRole('button', { name: '设置代理' }));
    await user.click(mode(/自动识别/));

    await user.click(apply());

    expect(apply()).toBeDisabled();
    expect(screen.getByRole('button', { name: '取消' })).toBeDisabled();
  });
});
