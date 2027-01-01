import { act, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { account, sampleSnapshot } from '../../bridge/mock-data';
import { autoTarget } from '../../domain/rotation';
import { useAccounts } from '../../state/accounts';
import { loadLaunch, rememberRecentProxy, saveLaunch } from '../../state/prefs';
import { useSessions } from '../../state/sessions';
import { useUi } from '../../state/ui';
import { resetApp } from '../../test/harness';
import { modelBox, openDialog, prepare, radio, show, start } from '../../test/newSessionDialog';

vi.mock('../../terminal/managed', () => import('../../test/fakeTerminal'));

beforeEach(() => {
  resetApp();
});

describe('NewSessionDialog', () => {
  it('starts an auto-rotating session in the home folder by default', async () => {
    const { user, create } = await openDialog();

    expect(screen.getByRole('radio', { name: /自动轮换 · Pro/ })).toBeChecked();
    expect(screen.getByRole('textbox', { name: '工作目录' })).toHaveValue('/Users/me');
    await user.click(start());

    await waitFor(() => {
      expect(create).toHaveBeenCalledWith(
        expect.objectContaining({ account: 'auto:Pro', model: '', cwd: '/Users/me', resume: '' }),
        expect.any(Function),
      );
    });
    expect(useUi.getState().dialogs).toEqual([]);
    expect(useSessions.getState().sessions).toHaveLength(1);
  });

  it('pins the session to the account chosen and says what that means', async () => {
    const { user, create } = await openDialog();

    await user.click(radio('bob.work@gmail.com'));
    expect(screen.getByText(/这个会话只使用 bob\.work/)).toBeInTheDocument();
    await user.click(start());

    await waitFor(() => {
      expect(create).toHaveBeenCalledWith(
        expect.objectContaining({ account: 'bob.work@gmail.com' }),
        expect.any(Function),
      );
    });
  });

  it('does not offer an account that has to sign in again', async () => {
    await openDialog();

    expect(radio('dave@gmail.com')).toBeDisabled();
    expect(screen.getByText('需要重新登录')).toBeInTheDocument();
  });

  it('does not offer an account whose region Google refuses, and says so', async () => {
    const snapshot = sampleSnapshot();
    snapshot.accounts.push(account('erin@gmail.com', { quota: { state: 'unsupported_region' } }));
    await openDialog(undefined, { snapshot });

    expect(radio('erin@gmail.com')).toBeDisabled();
    expect(screen.getByText('地区受限')).toBeInTheDocument();
  });

  it('moves between accounts with the arrow keys, skipping the ones it cannot use', async () => {
    const { user } = await openDialog();
    screen.getByRole('radio', { name: /自动轮换/ }).focus();

    await user.keyboard('{ArrowDown}');
    expect(radio('alice@gmail.com')).toBeChecked();
    await user.keyboard('{ArrowUp}{ArrowUp}');
    expect(radio('carol@gmail.com')).toBeChecked();
    await user.keyboard('{ArrowDown}');
    expect(screen.getByRole('radio', { name: /自动轮换/ })).toBeChecked();
  });

  it('tells which accounts can use Gemini 4 Neon and Carbon where one is picked, and claims nothing it does not know', async () => {
    await openDialog();

    expect(radio('alice@gmail.com')).toHaveTextContent('支持 Gemini 4 Neon, Gemini 4 Carbon');
    expect(radio('bob.work@gmail.com')).toHaveTextContent('无 Gemini 4 Neon, Gemini 4 Carbon');
    expect(radio('dave@gmail.com')).not.toHaveTextContent('Gemini 4');
  });

  it('reads ~ as the home folder', async () => {
    const { user, create } = await openDialog();

    const folder = screen.getByRole('textbox', { name: '工作目录' });
    await user.clear(folder);
    await user.type(folder, '~/code/demo');
    await user.click(start());

    await waitFor(() => {
      expect(create).toHaveBeenCalledWith(expect.objectContaining({ cwd: '/Users/me/code/demo' }), expect.any(Function));
    });
  });

  it('fills in the folder picked in the system dialog', async () => {
    const { user } = await openDialog();

    await user.click(screen.getByRole('button', { name: '选择…' }));

    await waitFor(() => {
      expect(screen.getByRole('textbox', { name: '工作目录' })).toHaveValue('/Users/me/projects/picked-folder');
    });
  });

  it('fills in a recently used folder without starting the session', async () => {
    saveLaunch({ cwd: '/Users/me/older', account: autoTarget('Pro'), model: '' });
    saveLaunch({ cwd: '/Users/me/work', account: autoTarget('Pro'), model: '' });
    const { user, create } = await openDialog();

    await user.click(screen.getByRole('button', { name: /older/ }));

    expect(screen.getByRole('textbox', { name: '工作目录' })).toHaveValue('/Users/me/older');
    expect(start()).toBeEnabled();
    expect(create).not.toHaveBeenCalled();
  });

  it('starts from what was chosen last time', async () => {
    saveLaunch({ cwd: '/Users/me/work', account: 'bob.work@gmail.com', model: 'claude-sonnet-4-6' });

    await openDialog();

    expect(screen.getByRole('textbox', { name: '工作目录' })).toHaveValue('/Users/me/work');
    expect(radio('bob.work@gmail.com')).toBeChecked();
    expect(modelBox()).toHaveValue('Claude Sonnet 4.6 (Thinking)');
  });

  it('offers the account with the most left when the one chosen last time cannot be used any more', async () => {
    saveLaunch({ cwd: '/Users/me/work', account: 'dave@gmail.com', model: '' });

    await openDialog();

    expect(radio('alice@gmail.com')).toBeChecked();
  });

  it('stays open and can be tried again when the session does not start', async () => {
    const { user } = await openDialog();
    const folder = screen.getByRole('textbox', { name: '工作目录' });
    await user.clear(folder);
    await user.type(folder, '/missing');

    await user.click(start());

    await waitFor(() => {
      expect(useUi.getState().toasts.map((toast) => toast.message)).toEqual(['找不到工作目录']);
    });
    expect(screen.getByRole('dialog')).toBeInTheDocument();
    expect(start()).toBeEnabled();
  });

  it('cannot start without a folder', async () => {
    const { user } = await openDialog();

    await user.clear(screen.getByRole('textbox', { name: '工作目录' }));

    expect(start()).toBeDisabled();
  });

  it('asks for an account first when there are none, and lets the network proxy be set up before adding one', async () => {
    const { bridge, user } = await openDialog(undefined, { snapshot: { ...sampleSnapshot(), accounts: [] } });

    expect(start()).toBeDisabled();
    await user.click(await screen.findByRole('button', { name: '设置代理' }));
    await user.click(screen.getByRole('radio', { name: /手动指定/ }));
    await user.type(screen.getByRole('textbox', { name: '代理地址' }), '127.0.0.1:7897');
    await user.click(screen.getByRole('button', { name: '应用' }));
    await waitFor(() => {
      expect(bridge.controls.proxy()).toMatchObject({ mode: 'manual', url: 'http://127.0.0.1:7897' });
    });

    await user.click(screen.getByRole('button', { name: '添加账号' }));
    expect(useUi.getState().dialogs.map((dialog) => dialog.kind)).toEqual(['new-session', 'add-account']);

    act(() => {
      useUi.getState().close();
      useAccounts.setState({ snapshot: sampleSnapshot() });
    });

    // The network proxy already applies to the session, so its own proxy starts empty.
    const proxyInput = await screen.findByRole('textbox', { name: '这个会话的代理（可选）' });
    expect(proxyInput).toHaveValue('');
    expect(screen.queryByRole('checkbox', { name: /同时设为网络代理/ })).toBeNull();
  });

  it('normalizes a session’s proxy, makes it the network proxy while there is none, and remembers it', async () => {
    const { bridge, user, create } = await openDialog();

    const proxyInput = screen.getByRole('textbox', { name: '这个会话的代理（可选）' });
    await user.type(proxyInput, '127.0.0.1:7890');
    expect(screen.getByRole('checkbox', { name: /同时设为网络代理/ })).toBeChecked();

    await user.click(start());

    await waitFor(() => {
      expect(create).toHaveBeenCalledWith(
        expect.objectContaining({ proxy: 'http://127.0.0.1:7890' }),
        expect.any(Function),
      );
    });
    expect(bridge.controls.proxy()).toMatchObject({ mode: 'manual', url: 'http://127.0.0.1:7890' });
    expect(loadLaunch().recentProxies).toEqual(['http://127.0.0.1:7890']);
  });

  it('keeps a session’s own proxy to the session when a network proxy is already set', async () => {
    const { bridge, user, create } = await openDialog(undefined, { proxy: { mode: 'auto' } });

    await user.type(screen.getByRole('textbox', { name: '这个会话的代理（可选）' }), '127.0.0.1:7890');
    expect(screen.getByRole('checkbox', { name: /同时设为网络代理/ })).not.toBeChecked();
    await user.click(start());

    await waitFor(() => {
      expect(create).toHaveBeenCalledWith(
        expect.objectContaining({ proxy: 'http://127.0.0.1:7890' }),
        expect.any(Function),
      );
    });
    expect(bridge.controls.proxy().mode).toBe('auto');
  });

  it('does not start a session on the proxy an earlier session used, only offers it again', async () => {
    saveLaunch({ cwd: '/Users/me', account: autoTarget('Pro'), model: '', proxy: 'http://127.0.0.1:7890' });
    const { user, create } = await openDialog();

    const proxyInput = screen.getByRole('textbox', { name: '这个会话的代理（可选）' });
    expect(proxyInput).toHaveValue('');
    await user.click(start());

    await waitFor(() => {
      expect(create).toHaveBeenCalledWith(expect.objectContaining({ proxy: '' }), expect.any(Function));
    });
  });

  it('offers the recent proxies as choices, can clear the field, and blocks an address nobody supports', async () => {
    saveLaunch({ cwd: '/Users/me', account: autoTarget('Pro'), model: '', proxy: 'http://127.0.0.1:7890' });
    rememberRecentProxy('socks5://127.0.0.1:1080');
    const { user, create } = await openDialog();

    const proxyInput = screen.getByRole('textbox', { name: '这个会话的代理（可选）' });
    await user.click(screen.getByRole('button', { name: 'socks5://127.0.0.1:1080' }));
    expect(proxyInput).toHaveValue('socks5://127.0.0.1:1080');
    await user.click(screen.getByRole('button', { name: '清空' }));
    expect(proxyInput).toHaveValue('');
    await user.click(screen.getByRole('button', { name: '127.0.0.1:7890' }));
    expect(proxyInput).toHaveValue('http://127.0.0.1:7890');

    await user.clear(proxyInput);
    await user.type(proxyInput, 'ftp://127.0.0.1:21');
    expect(screen.getByRole('alert')).toHaveTextContent('仅支持 http、https、socks5 或 socks5h 代理');
    expect(start()).toBeDisabled();
    expect(create).not.toHaveBeenCalled();
  });

  describe('continuing a conversation on another account', () => {
    async function openResume(model = 'claude-sonnet-4-6') {
      const bridge = await prepare();
      const replaced = await useSessions
        .getState()
        .start({ account: 'bob.work@gmail.com', model, cwd: '/Users/me/demo' });
      const preset = {
        cwd: '/Users/me/demo',
        model,
        resume: { conversationId: 'conv-9', replaces: replaced },
      };
      return { ...show(bridge, preset), replaced };
    }

    it('does not offer an account that cannot run the model of the conversation', async () => {
      await openResume();

      expect(radio('alice@gmail.com')).toBeDisabled();
      expect(radio('alice@gmail.com')).toHaveTextContent('不支持这个会话的模型');
      expect(radio('carol@gmail.com')).toBeEnabled();
    });

    it('prefers the account with the most left among those that can run the model', async () => {
      await openResume('gemini-3.8-flash-low');

      expect(radio('alice@gmail.com')).toBeChecked();
      expect(radio('alice@gmail.com')).toBeEnabled();
    });

    it('keeps the folder and model, offers another account and replaces the old session', async () => {
      const { user, create, replaced } = await openResume();
      useSessions.getState().rename(replaced, '登录排查');

      expect(screen.getByRole('dialog', { name: '换个账号继续' })).toBeInTheDocument();
      expect(screen.getByRole('textbox', { name: '工作目录' })).toHaveAttribute('readonly');
      expect(modelBox()).toBeDisabled();
      expect(modelBox()).toHaveDisplayValue('Claude Sonnet 4.6 (Thinking)');
      expect(radio('bob.work@gmail.com')).not.toBeChecked();
      expect(radio('carol@gmail.com')).toBeChecked();

      await user.click(screen.getByRole('button', { name: '继续对话' }));

      await waitFor(() => {
        expect(create).toHaveBeenCalledWith(
          expect.objectContaining({
            account: 'carol@gmail.com',
            resume: 'conv-9',
            cwd: '/Users/me/demo',
            model: 'claude-sonnet-4-6',
          }),
          expect.any(Function),
        );
      });
      await waitFor(() => {
        expect(useSessions.getState().sessions.some((session) => session.id === replaced)).toBe(false);
      });
      expect(useSessions.getState().sessions).toHaveLength(1);
      expect(useSessions.getState().sessions[0]).toMatchObject({
        title: '登录排查',
        customTitle: '登录排查',
      });
    });

    it('keeps empty proxy when resuming a proxy-less session even if another session saved one', async () => {
      saveLaunch({ cwd: '/Users/me', account: autoTarget('Pro'), model: '', proxy: 'http://127.0.0.1:7890' });
      const bridge = await prepare();
      const replaced = await useSessions
        .getState()
        .start({ account: 'bob.work@gmail.com', model: 'claude-sonnet-4-6', cwd: '/Users/me/demo' });
      const { user, create } = show(bridge, {
        cwd: '/Users/me/demo',
        model: 'claude-sonnet-4-6',
        proxy: '',
        resume: { conversationId: 'conv-9', replaces: replaced },
      });

      const proxyInput = screen.getByRole('textbox', { name: '这个会话的代理（可选）' });
      expect(proxyInput).toHaveValue('');

      await user.click(screen.getByRole('button', { name: '继续对话' }));

      await waitFor(() => {
        expect(create).toHaveBeenCalledWith(
          expect.objectContaining({ proxy: '', resume: 'conv-9' }),
          expect.any(Function),
        );
      });
    });

    it('unlocks model selection when switching manually and falls back to default when unsupported', async () => {
      const bridge = await prepare();
      const replaced = await useSessions
        .getState()
        .start({ account: 'bob.work@gmail.com', model: 'claude-sonnet-4-6', cwd: '/Users/me/demo' });
      const { user } = show(bridge, {
        cwd: '/Users/me/demo',
        model: 'claude-sonnet-4-6',
        resume: { conversationId: 'conv-9', replaces: replaced, unlockModel: true },
      });

      expect(modelBox()).toBeEnabled();
      expect(radio('alice@gmail.com')).toBeEnabled();

      await user.click(radio('carol@gmail.com'));
      await user.selectOptions(modelBox(), 'Claude Sonnet 4.6 (Thinking)');
      await user.click(radio('alice@gmail.com'));
      expect(modelBox()).toHaveValue('');
      expect(screen.getByText(/已改用默认模型/)).toBeInTheDocument();
    });
  });

  it('lets the user pick a recent conversation to resume with its workspace prefilled', async () => {
    const { user, create } = await openDialog();

    const historyTab = await screen.findByRole('tab', { name: /继续历史对话/ });
    await user.click(historyTab);
    await user.click(screen.getByRole('option', { name: /排查接口超时与连接池泄漏/ }));

    expect(screen.getByRole('textbox', { name: '工作目录' })).toHaveValue('/Users/me/projects/api-gateway');
    await user.click(screen.getByRole('button', { name: '继续对话' }));

    await waitFor(() => {
      expect(create).toHaveBeenCalledWith(
        expect.objectContaining({
          cwd: '/Users/me/projects/api-gateway',
          resume: 'conv-recent-2',
        }),
        expect.any(Function),
      );
    });
  });
});
