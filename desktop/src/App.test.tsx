import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { App } from './App';
import type { MockBridge, MockOptions } from './bridge/mock-types';
import { account, sampleSnapshot } from './bridge/mock-data';
import { loadPendingResume } from './state/prefs';
import { useSessions } from './state/sessions';
import { useUi } from './state/ui';
import { created } from './test/fakeTerminal';
import { installBridge, resetApp } from './test/harness';
import { statusOn } from './test/sessionStatus';

vi.mock('./terminal/managed', () => import('./test/fakeTerminal'));

const SLOW = { timeout: 3000 };

function launch(options?: MockOptions) {
  const bridge = installBridge(options);
  render(<App />);
  return { bridge, user: userEvent.setup() };
}

/** Types a command into the live session, as the user would in its terminal. */
async function play(bridge: MockBridge, id: string, command: string) {
  await act(async () => {
    bridge.writeSession(id, `${command}\r`);
    await Promise.resolve();
  });
}

const activeId = (): string => useSessions.getState().activeId ?? '';

async function startSession(user: ReturnType<typeof userEvent.setup>, account?: RegExp) {
  const [open] = await screen.findAllByRole('button', { name: /新建会话/ });
  await user.click(open as HTMLElement);
  const dialog = await screen.findByRole('dialog', { name: '新建会话' });
  if (account) await user.click(within(dialog).getByRole('radio', { name: account }));
  await user.click(within(dialog).getByRole('button', { name: '开始会话' }));
  await waitFor(() => {
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });
}

const untilRunning = () =>
  waitFor(() => {
    expect(useSessions.getState().sessions.at(-1)?.status?.state).toBe('running');
  }, SLOW);

beforeEach(() => {
  resetApp();
});

describe('opening the app', () => {
  it('shows the accounts and invites the user to start a session', async () => {
    const { user } = launch();

    expect(await screen.findByRole('heading', { name: '开始一个新会话' })).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: '展开账号面板' }));
    expect(screen.getByRole('button', { name: /^alice.*78%/ })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /^dave.*需要重新登录/ })).toBeInTheDocument();
    expect(screen.getByText('还没有会话')).toBeInTheDocument();
  });

  it('marks an account whose region Google refuses', async () => {
    const snapshot = sampleSnapshot();
    snapshot.accounts.push(account('erin@gmail.com', { quota: { state: 'unsupported_region' } }));
    const { user } = launch({ snapshot });

    await user.click(await screen.findByRole('button', { name: '展开账号面板' }));
    expect(await screen.findByRole('button', { name: /^erin.*地区受限/ })).toBeInTheDocument();
  });

  it('explains what to do when agy is not installed', async () => {
    launch({ health: { agy_installed: false, agy_path: '/Users/me/.local/bin/agy', hook_problem: null } });

    expect(await screen.findByRole('heading', { name: '没有找到 Antigravity' })).toBeInTheDocument();
    expect(screen.getByText(/已查找：\/Users\/me\/\.local\/bin\/agy，/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: '重试' })).toBeInTheDocument();
  });

  it('offers to switch on the pieces automatic rotation needs, and does it', async () => {
    // Boot's automatic repair still leaves the hook broken; the manual retry then fixes it.
    const broken = { agy_installed: true, agy_path: '/Users/me/.local/bin/agy', hook_problem: 'missing' };
    const bridge = installBridge({ health: broken });
    vi.spyOn(bridge, 'health')
      .mockResolvedValueOnce(broken)
      .mockResolvedValueOnce(broken)
      .mockResolvedValue({ ...broken, hook_problem: null });
    render(<App />);
    const user = userEvent.setup();

    await user.click(await screen.findByRole('button', { name: '一键启用' }));

    await waitFor(() => {
      expect(screen.queryByRole('button', { name: '一键启用' })).not.toBeInTheDocument();
    });
    expect(screen.getByText('已启用额度用尽提醒')).toBeInTheDocument();
  });

  it('marks, in the sidebar, the accounts that can use Gemini 4 Neon and Carbon and only those', async () => {
    const { user } = launch();

    await user.click(await screen.findByRole('button', { name: '展开账号面板' }));
    expect(
      await screen.findByRole('button', { name: /^alice.*支持 Gemini 4 Neon, Gemini 4 Carbon.*78%/ }),
    ).toBeInTheDocument();
    expect(screen.getAllByRole('img', { name: '支持 Gemini 4 Neon, Gemini 4 Carbon' })).toHaveLength(1);
    expect(screen.getByRole('button', { name: /^bob\.work/ })).not.toHaveAccessibleName(/Gemini 4/);
    // What accounts may use differs, so the sidebar does not pool the models of all of them.
    expect(screen.queryByText(/共用额度的模型/)).not.toBeInTheDocument();
  });

  it('marks nothing before agy has said what an account may use', async () => {
    const unlisted = { slot_email: null, accounts: [account('alice@gmail.com', { quota: { state: 'ok' } })] };
    launch({ snapshot: unlisted });
    await screen.findByRole('heading', { name: '开始一个新会话' });

    expect(screen.queryByRole('img', { name: /Gemini 4/ })).not.toBeInTheDocument();
  });

  it('shows both families of quota in the sidebar without opening anything', async () => {
    const { user } = launch();

    await user.click(await screen.findByRole('button', { name: '展开账号面板' }));
    const bob = within(await screen.findByRole('button', { name: /^bob\.work/ }));

    const left = (name: string) => bob.getByRole('progressbar', { name }).getAttribute('aria-valuenow');
    expect(left('bob.work 的 Gemini 5 小时额度')).toBe('12');
    expect(left('bob.work 的 Gemini 每周额度')).toBe('41');
    expect(left('bob.work 的 Claude · GPT 5 小时额度')).toBe('54');
    expect(left('bob.work 的 Claude · GPT 每周额度')).toBe('66');
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });
});

describe('sessions', () => {
  it('starts one from the invitation and lists it', async () => {
    const { user } = launch();

    await startSession(user);

    const item = await screen.findByRole('button', { name: /^me\b.*自动轮换/ });
    expect(item).toHaveAttribute('aria-current', 'true');
    expect(screen.queryByRole('heading', { name: '开始一个新会话' })).not.toBeInTheDocument();
    expect(useSessions.getState().sessions).toHaveLength(1);
  });

  it('runs several at once, each on its own account, and switches between them', async () => {
    const { user } = launch();
    await startSession(user, /bob\.work@gmail\.com/);
    await startSession(user, /alice@gmail\.com/);

    const bob = screen.getByRole('button', { name: /bob\.work · 固定/ });
    const alice = screen.getByRole('button', { name: /alice · 固定/ });
    expect(alice).toHaveAttribute('aria-current', 'true');
    expect(bob).toHaveAttribute('aria-current', 'false');

    await user.click(bob);
    expect(bob).toHaveAttribute('aria-current', 'true');
    expect(alice).toHaveAttribute('aria-current', 'false');

    const mod = /mac/i.test(navigator.platform) ? 'Meta' : 'Control';
    await user.keyboard(`{${mod}>}2{/${mod}}`);
    expect(alice).toHaveAttribute('aria-current', 'true');
    await user.keyboard(`{${mod}>}1{/${mod}}`);
    expect(bob).toHaveAttribute('aria-current', 'true');
  });

  it('asks before ending a running session, and ends it on confirmation', async () => {
    const { bridge, user } = launch();
    await startSession(user);
    const id = activeId();

    await user.click(screen.getByRole('button', { name: '关闭会话 me' }));
    await user.click(await screen.findByRole('button', { name: '取消' }));
    expect(useSessions.getState().sessions).toHaveLength(1);

    await user.click(screen.getByRole('button', { name: '关闭会话 me' }));
    await user.click(await screen.findByRole('button', { name: '结束会话' }));

    expect(useSessions.getState().sessions).toEqual([]);
    expect(bridge.controls.closed).toEqual([id]);
    expect(await screen.findByRole('heading', { name: '开始一个新会话' })).toBeInTheDocument();
  });

  it('stops a pinned session when its account runs out and offers to continue on another', async () => {
    const { bridge, user } = launch();
    await startSession(user, /bob\.work@gmail\.com/);
    await untilRunning();

    await play(bridge, activeId(), '/exhaust');

    expect(await screen.findByText('bob.work@gmail.com 的额度已用完')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: '换个账号继续' }));
    const dialog = await screen.findByRole('dialog', { name: '换个账号继续' });
    expect(within(dialog).getByRole('radio', { name: /bob\.work@gmail\.com/ })).not.toBeChecked();
  });

  it('reports a session that could not start and lets the user close it', async () => {
    const { bridge, user } = launch();
    await startSession(user, /bob\.work@gmail\.com/);
    await untilRunning();

    await play(bridge, activeId(), '/fail');

    expect(await screen.findByText('登录的账号与所选账号不一致，已取消启动')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: '关闭' }));
    expect(useSessions.getState().sessions).toEqual([]);
  });

  it('switches accounts in place from the session header and keeps proxy', async () => {
    const { bridge, user } = launch();
    const [open] = await screen.findAllByRole('button', { name: /新建会话/ });
    await user.click(open as HTMLElement);
    const dialog = await screen.findByRole('dialog', { name: '新建会话' });
    await user.type(within(dialog).getByRole('textbox', { name: '这个会话的代理（可选）' }), 'socks5://u:p@127.0.0.1:1080');
    await user.click(within(dialog).getByRole('button', { name: '开始会话' }));
    await waitFor(() => {
      expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    });
    await untilRunning();

    expect(screen.getByText('socks5://127.0.0.1:1080')).toBeInTheDocument();
    expect(screen.queryByText(/u:p/)).not.toBeInTheDocument();
    const id = activeId();

    const swap = vi.spyOn(bridge, 'swapSession');
    const create = vi.spyOn(bridge, 'createSession');
    await user.click(within(screen.getByRole('banner')).getByRole('button', { name: /自动轮换/ }));
    const switchDialog = await screen.findByRole('dialog', { name: '换个账号（原地续接）' });
    await user.click(within(switchDialog).getByRole('radio', { name: /carol/ }));
    await user.click(within(switchDialog).getByRole('button', { name: '切换账号' }));
    await waitFor(() => {
      expect(swap).toHaveBeenCalledWith(id, 'carol@gmail.com');
    });
    expect(create).not.toHaveBeenCalled();
    expect(activeId()).toBe(id);
    expect(screen.getByText('socks5://127.0.0.1:1080')).toBeInTheDocument();
    await waitFor(() => {
      expect(screen.getByRole('banner')).toHaveTextContent(/carol/);
    });
  });

  it('continues the conversation of a session that has ended', async () => {
    const { bridge, user } = launch();
    await startSession(user, /bob\.work@gmail\.com/);
    await untilRunning();
    const first = activeId();
    const conversation = useSessions.getState().sessions[0]?.status?.conversation_id ?? '';
    const create = vi.spyOn(bridge, 'createSession');

    await play(bridge, first, '/exit');
    expect(await screen.findByText('会话已结束')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: '继续这个对话' }));

    await waitFor(() => {
      expect(create).toHaveBeenCalledWith(
        expect.objectContaining({ account: 'bob.work@gmail.com', resume: conversation }),
        expect.any(Function),
      );
    });
    await waitFor(() => {
      expect(useSessions.getState().sessions.map((session) => session.id)).not.toContain(first);
    });
    expect(useSessions.getState().sessions).toHaveLength(1);
  });

  it('shows the conversation title and live running/stopped status in the sidebar', async () => {
    const { bridge, user } = launch();
    await startSession(user, /bob\.work@gmail\.com/);
    await untilRunning();
    const id = activeId();

    const sidebar = within(screen.getByRole('complementary'));
    expect(sidebar.queryByRole('status', { name: '运行中' })).not.toBeInTheDocument();

    await play(bridge, id, '优化侧栏状态展示');
    expect(await sidebar.findByText('优化侧栏状态展示')).toBeInTheDocument();
    expect(sidebar.getByRole('status', { name: '运行中' })).toBeInTheDocument();

    await waitFor(() => {
      expect(sidebar.queryByRole('status', { name: '运行中' })).not.toBeInTheDocument();
    });

    await play(bridge, id, '/exit');
    expect(await screen.findByText('会话已结束')).toBeInTheDocument();
    expect(sidebar.queryByRole('status', { name: '运行中' })).not.toBeInTheDocument();
    expect(sidebar.queryByText('已停止')).not.toBeInTheDocument();
  });

  it('copies the workspace path when clicking the path in the session header', async () => {
    const { user } = launch();
    const writeText = vi.spyOn(navigator.clipboard, 'writeText').mockResolvedValue(undefined);
    await startSession(user);

    await user.click(screen.getByRole('button', { name: '复制工作目录路径 /Users/me' }));

    expect(writeText).toHaveBeenCalledWith('/Users/me');
    expect(await screen.findByText('已复制工作目录路径')).toBeInTheDocument();
  });

  it('cycles terminal appearance, scales font size with shortcuts, and refocuses after closing dialogs', async () => {
    const { user } = launch();
    await startSession(user);
    const term = created[0];
    expect(term).toBeDefined();
    if (!term) return;

    // Cycle appearance: auto -> dark -> light -> auto
    await user.click(screen.getByRole('button', { name: '终端外观：跟随系统（点击切换）' }));
    expect(screen.getByRole('button', { name: '终端外观：暗夜（点击切换）' })).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: '终端外观：暗夜（点击切换）' }));
    expect(screen.getByRole('button', { name: '终端外观：柔白（点击切换）' })).toBeInTheDocument();
    expect(term.theme?.background).toBe('#fafbfe');

    // Font size shortcuts Cmd+= / Cmd+- / Cmd+0 (or Ctrl+= / Ctrl+- / Ctrl+0 on Windows)
    const mod = /mac/i.test(navigator.platform) ? { metaKey: true } : { ctrlKey: true };
    fireEvent.keyDown(window, { key: '=', ...mod });
    expect(term.fontSize).toBe(14);
    fireEvent.keyDown(window, { key: '-', ...mod });
    expect(term.fontSize).toBe(13);
    fireEvent.keyDown(window, { key: '=', ...mod });
    fireEvent.keyDown(window, { key: '0', ...mod });
    expect(term.fontSize).toBe(13);

    // Refocuses active terminal when a modal dialog closes
    const focusBefore = term.focused;
    await user.click(screen.getByRole('button', { name: '管理' }));
    expect(await screen.findByRole('dialog', { name: '账号管理' })).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: '完成' }));
    expect(term.focused).toBeGreaterThan(focusBefore);
  });
});

describe('menu and window', () => {
  it('opens the dialogs the menu asks for', async () => {
    const { bridge } = launch();
    await screen.findByRole('heading', { name: '开始一个新会话' });

    act(() => {
      bridge.controls.emitMenu('accounts');
    });

    expect(await screen.findByRole('dialog', { name: '账号管理' })).toBeInTheDocument();
  });

  it('asks before the window closes while sessions are running', async () => {
    const { bridge, user } = launch();
    await startSession(user);

    act(() => {
      bridge.controls.requestClose();
    });

    const dialog = await screen.findByRole('dialog', { name: '退出 Agy 管家？' });
    expect(within(dialog).getByText('还有 1 个会话在运行，退出后它们都会结束。')).toBeInTheDocument();
    expect(within(dialog).getByRole('checkbox')).toBeChecked();
    await user.click(within(dialog).getByRole('button', { name: '取消' }));
    expect(useUi.getState().dialogs).toEqual([]);
  });

  it('lets the user choose which running sessions continue after quitting', async () => {
    const { bridge, user } = launch();
    await startSession(user);
    const first = activeId();
    useSessions.getState().applyStatus(first, {
      ...statusOn('alice@gmail.com'),
      conversation_id: 'conv-first',
      title: '会话一',
    });
    await startSession(user);
    const second = activeId();
    useSessions.getState().applyStatus(second, {
      ...statusOn('bob.work@gmail.com'),
      conversation_id: 'conv-second',
      title: '会话二',
    });
    const quit = vi.spyOn(bridge, 'quit');

    act(() => {
      bridge.controls.requestClose();
    });

    const dialog = await screen.findByRole('dialog', { name: '退出 Agy 管家？' });
    const boxes = within(dialog).getAllByRole('checkbox');
    expect(boxes).toHaveLength(2);
    expect(within(dialog).getByRole('checkbox', { name: /会话一/ })).toBeChecked();
    expect(within(dialog).getByRole('checkbox', { name: /会话二/ })).toBeChecked();

    await user.click(within(dialog).getByRole('checkbox', { name: /会话一/ }));
    await user.click(within(dialog).getByRole('button', { name: '退出' }));

    await waitFor(() => {
      expect(quit).toHaveBeenCalledTimes(1);
    });
    expect(loadPendingResume()).toEqual([second]);
  });

  it('keeps the pending choice untouched when quitting is cancelled', async () => {
    const { bridge, user } = launch();
    await startSession(user);
    const id = activeId();
    useSessions.getState().applyStatus(id, {
      ...statusOn('alice@gmail.com'),
      conversation_id: 'conv-one',
      title: '会话一',
    });

    act(() => {
      bridge.controls.requestClose();
    });
    const dialog = await screen.findByRole('dialog', { name: '退出 Agy 管家？' });
    await user.click(within(dialog).getByRole('checkbox', { name: /会话一/ }));
    await user.click(within(dialog).getByRole('button', { name: '取消' }));

    expect(useUi.getState().dialogs).toEqual([]);
    expect(loadPendingResume()).toEqual([]);
  });

  it('closes the window at once when nothing is running', async () => {
    const { bridge } = launch();
    await screen.findByRole('heading', { name: '开始一个新会话' });
    const quit = vi.spyOn(bridge, 'quit');

    act(() => {
      bridge.controls.requestClose();
    });

    expect(quit).toHaveBeenCalledTimes(1);
  });
});

describe('clicks', () => {
  it('still work when macOS hands the page the release before the press of a quick tap', async () => {
    launch();
    const [open] = await screen.findAllByRole('button', { name: /新建会话/ });

    // Both in one step: how slowly a busy machine renders must not come between the two events.
    act(() => {
      for (const type of ['mouseup', 'mousedown']) {
        open?.dispatchEvent(new MouseEvent(type, { bubbles: true, clientX: 30, clientY: 40 }));
      }
    });

    expect(await screen.findByRole('dialog', { name: '新建会话' }, SLOW)).toBeInTheDocument();
  });
});
