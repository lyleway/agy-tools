import { screen, waitFor, within, act, render } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { account, quotaOf, sampleSnapshot } from '../../bridge/mock-data';
import type { Quota } from '../../domain/types';
import { accountOf, useAccounts } from '../../state/accounts';
import { useUi } from '../../state/ui';
import { card, openDialog } from '../../test/accountsDialog';
import { installBridge, resetApp } from '../../test/harness';
import { DialogHost } from '../DialogHost';

beforeEach(() => {
  resetApp();
});

describe('AccountsDialog', () => {
  it('shows every account with its subscription tier without redundant login-type text', async () => {
    await openDialog();

    expect(within(card('alice@gmail.com')).getByText('Ultra')).toBeInTheDocument();
    expect(within(card('bob.work@gmail.com')).getByText('Pro', { selector: '.tier-badge' })).toBeInTheDocument();
    expect(within(card('carol@gmail.com')).getByText('Free')).toBeInTheDocument();
    expect(screen.queryByText('个人账号')).not.toBeInTheDocument();
    expect(screen.queryByText('Google 账号')).not.toBeInTheDocument();
  });

  it('shows what is left of each quota window under the right name', async () => {
    await openDialog();

    const alice = within(card('alice@gmail.com'));
    const left = (name: string) => alice.getByRole('progressbar', { name }).getAttribute('aria-valuenow');
    expect(left('Gemini 5 小时额度')).toBe('78');
    expect(left('Gemini 每周额度')).toBe('92');
    expect(left('Claude · GPT 5 小时额度')).toBe('100');
    expect(left('Claude · GPT 每周额度')).toBe('100');
    const bob = within(card('bob.work@gmail.com'));
    expect(bob.getByRole('progressbar', { name: 'Gemini 5 小时额度' })).toHaveAttribute('aria-valuenow', '12');
    expect(bob.getByRole('progressbar', { name: 'Claude · GPT 每周额度' })).toHaveAttribute('aria-valuenow', '66');
  });

  it('says on hover that the report leaves a window out', async () => {
    const quota: Quota = {
      state: 'ok',
      checked_at: Date.now() / 1000,
      buckets: { gw: { pct: 98, reset: new Date(Date.now() + 52 * 3_600_000).toISOString() } },
    };
    await openDialog({ slot_email: null, accounts: [account('erin@gmail.com', { quota })] });

    const erin = within(card('erin@gmail.com'));
    const windowOf = (name: string) => erin.getByRole('progressbar', { name }).closest('.quota-row');
    expect(windowOf('Gemini 5 小时额度')).toHaveAttribute('title', '官方没有给出这项额度');
    expect(windowOf('Claude · GPT 每周额度')).toHaveAttribute('title', '官方没有给出这项额度');
    expect(windowOf('Gemini 每周额度')).not.toHaveAttribute('title');
  });

  it('names, on each card, the models that account itself may use', async () => {
    await openDialog();

    const alice = within(card('alice@gmail.com'));
    expect(alice.getByText('Gemini 4 Neon')).toBeInTheDocument();
    expect(alice.getByText('Gemini 3.8 Flash')).toBeInTheDocument();
    expect(alice.getByText('Claude Opus 5.5')).toBeInTheDocument();
    const bob = within(card('bob.work@gmail.com'));
    expect(bob.getByText('Gemini 3.8 Flash')).toBeInTheDocument();
    expect(bob.getByText('Claude Opus 4.6')).toBeInTheDocument();
    expect(bob.queryByText('Gemini 4 Neon')).not.toBeInTheDocument();
    expect(bob.queryByText(/5\.5/)).not.toBeInTheDocument();
  });

  it('makes Gemini 4 Neon and Carbon stand out from other models', async () => {
    await openDialog();

    const alice = within(card('alice@gmail.com'));
    expect(alice.getByText('Gemini 4 Neon')).toHaveClass('quotas__model--next');
    expect(alice.getByText('Gemini 4 Carbon')).toHaveClass('quotas__model--next');
    expect(alice.getByText('Gemini 4 Hydrogen')).not.toHaveClass('quotas__model--next');
    expect(alice.getByText('Gemini 3.8 Flash')).not.toHaveClass('quotas__model--next');
    expect(alice.getByText('Orchestrator (Neon)')).not.toHaveClass('quotas__model--next');
  });

  it('says on each card whether the account can use Gemini 4 Neon and Carbon, and claims nothing it does not know', async () => {
    const snapshot = sampleSnapshot();
    snapshot.accounts.push(account('erin@gmail.com', { quota: { state: 'unsupported_region' } }));
    await openDialog(snapshot);

    expect(within(card('alice@gmail.com')).getByText('支持 Gemini 4 Neon, Gemini 4 Carbon')).toBeInTheDocument();
    expect(within(card('bob.work@gmail.com')).getByText('无 Gemini 4 Neon, Gemini 4 Carbon')).toBeInTheDocument();
    expect(within(card('carol@gmail.com')).getByText('无 Gemini 4 Neon, Gemini 4 Carbon')).toBeInTheDocument();
    expect(within(card('dave@gmail.com')).queryByText(/Gemini 4 Neon/)).not.toBeInTheDocument();
    expect(within(card('erin@gmail.com')).queryByText(/Gemini 4 Neon/)).not.toBeInTheDocument();
  });

  it('shows per-family warmup status on the account card', async () => {
    const active = quotaOf({ gw: 80, g5: 80, cw: 80, c5: 80 });
    const snapshot = {
      slot_email: null,
      accounts: [
        account('alice@gmail.com', {
          quota: active,
          warmup: { gemini: { status: 'pending' }, claude: { status: 'warmed' } },
        }),
        account('bob.work@gmail.com', {
          quota: active,
          warmup: { claude: { status: 'warming' } },
        }),
      ],
    };
    await openDialog(snapshot);
    const alice = within(card('alice@gmail.com'));
    expect(alice.getByText('待预热')).toBeInTheDocument();
    expect(alice.getByText('已自动预热')).toBeInTheDocument();
    expect(within(card('bob.work@gmail.com')).getByText('预热中')).toBeInTheDocument();
  });

  it('counts the accounts and how many of them can use Gemini 4 Neon and Carbon', async () => {
    await openDialog();

    expect(screen.getByText('共 4 个账号')).toBeInTheDocument();
    expect(screen.getByText('1 个支持 Gemini 4 Neon, Gemini 4 Carbon')).toBeInTheDocument();
  });

  it('counts the accounts without a Gemini 4 Neon/Carbon tally when none of them can use it', async () => {
    const standard = account('bob@gmail.com');
    await openDialog({ slot_email: null, accounts: [standard] });

    expect(screen.getByText('共 1 个账号')).toBeInTheDocument();
    expect(screen.queryByText(/个支持 Gemini 4 Neon, Gemini 4 Carbon/)).not.toBeInTheDocument();
  });

  it('says what is wrong with an account that cannot be used, and offers to sign in again', async () => {
    const { user } = await openDialog();

    const dave = within(card('dave@gmail.com'));
    expect(dave.getByText('需要重新登录', { selector: 'p, p *' })).toBeInTheDocument();
    await user.click(dave.getByRole('button', { name: '重新登录' }));

    expect(useUi.getState().dialogs).toEqual([{ kind: 'add-account' }]);
  });

  it('marks only the account Google refuses by region', async () => {
    const snapshot = sampleSnapshot();
    snapshot.accounts.push(account('erin@gmail.com', { quota: { state: 'unsupported_region' } }));
    await openDialog(snapshot);

    expect(within(card('alice@gmail.com')).queryByText('地区可用')).not.toBeInTheDocument();
    const erin = within(card('erin@gmail.com'));
    expect(erin.getByText('地区受限')).toBeInTheDocument();
    expect(erin.getByText('Google 判定该账号所在地区暂不支持 Antigravity。')).toBeInTheDocument();
    expect(within(card('dave@gmail.com')).queryByText(/地区/)).not.toBeInTheDocument();
  });

  it('allows collapsing and expanding individual account cards', async () => {
    const { user } = await openDialog();
    const alice = within(card('alice@gmail.com'));

    expect(alice.getByText('Gemini 4 Neon')).toBeInTheDocument();
    await user.click(alice.getByRole('button', { name: '收起 alice' }));
    expect(alice.queryByText('Gemini 4 Neon')).not.toBeInTheDocument();
    expect(alice.getByText('G 78% · C 100%')).toBeInTheDocument();

    await user.click(alice.getByRole('button', { name: '展开 alice' }));
    expect(alice.getByText('Gemini 4 Neon')).toBeInTheDocument();
  });

  it('explicitly says when network or proxy is unreachable without cached quota', async () => {
    const snapshot = sampleSnapshot();
    snapshot.accounts.push(account('frank@gmail.com', { quota: { state: 'timeout' } }));
    await openDialog(snapshot);

    const frank = within(card('frank@gmail.com'));
    expect(frank.getByText('网络或代理不可用，无法连接 Google')).toBeInTheDocument();
    expect(frank.queryAllByRole('progressbar')).toHaveLength(0);
  });

  it('opens the page where Google names the country an account is associated with', async () => {
    const { bridge, user } = await openDialog();
    const open = vi.spyOn(bridge, 'openUrl');

    await user.click(within(card('bob.work@gmail.com')).getByRole('button', { name: '查看所属国家' }));

    expect(open).toHaveBeenCalledWith(
      'https://policies.google.com/country-association-form?source=policies-site&pageId=none&authuser=bob.work%40gmail.com',
    );
  });

  it('asks before removing an account, and lets the user change their mind', async () => {
    const { bridge, user } = await openDialog();
    const alice = within(card('alice@gmail.com'));

    await user.click(alice.getByRole('button', { name: '移除' }));
    expect(alice.getByText('从管家中移除这个账号？')).toBeInTheDocument();
    await user.click(alice.getByRole('button', { name: '取消' }));
    expect(alice.queryByText('从管家中移除这个账号？')).not.toBeInTheDocument();
    expect(accountOf(await bridge.accounts(), 'alice@gmail.com')).toBeDefined();

    await user.click(alice.getByRole('button', { name: '移除' }));
    await user.click(alice.getByRole('button', { name: '移除' }));

    await waitFor(() => {
      expect(screen.queryByText('alice@gmail.com')).not.toBeInTheDocument();
    });
    expect(accountOf(await bridge.accounts(), 'alice@gmail.com')).toBeUndefined();
  });

  it('refreshes the quota on request', async () => {
    const { bridge, user } = await openDialog();
    const refresh = vi.spyOn(bridge, 'startRefresh');

    await user.click(screen.getByRole('button', { name: '立即刷新' }));

    expect(refresh).toHaveBeenCalledWith(true);
  });

  it('opens the add-account flow on top of itself', async () => {
    useUi.getState().open({ kind: 'accounts' });
    const { user } = await openDialog();

    await user.click(screen.getByRole('button', { name: '添加账号' }));

    expect(useUi.getState().dialogs.map((dialog) => dialog.kind)).toEqual(['accounts', 'add-account']);
  });

  it('explains how to start when there are no accounts', async () => {
    await openDialog({ ...sampleSnapshot(), accounts: [] });

    expect(screen.getByText(/还没有账号/)).toBeInTheDocument();
  });

  it('highlights repeated auth_failed stale data and offers refresh and re-login right on the card', async () => {
    const snapshot = sampleSnapshot();
    const [base] = snapshot.accounts;
    if (!base) throw new Error('missing sample account');
    snapshot.accounts[0] = {
      ...base,
      quota: {
        ...base.quota,
        failure: 'auth_failed',
        failures: 3,
      },
    };
    const { bridge, user } = await openDialog(snapshot);
    const refresh = vi.spyOn(bridge, 'startRefresh');

    const alice = within(card('alice@gmail.com'));
    expect(alice.getByText(/登录校验反复失败，请重新登录/)).toBeInTheDocument();
    expect(alice.getByRole('button', { name: '重新登录' })).toBeInTheDocument();
    await user.click(alice.getByRole('button', { name: '刷新' }));
    expect(refresh).toHaveBeenCalledWith(true, 'alice@gmail.com');
  });

  it('offers refresh and re-login on first auth_failed and refresh on timeout', async () => {
    const snapshot = sampleSnapshot();
    const [first, second] = snapshot.accounts;
    if (!first || !second) throw new Error('missing sample accounts');
    snapshot.accounts[0] = {
      ...first,
      quota: { ...first.quota, failure: 'auth_failed', failures: 1 },
    };
    snapshot.accounts[1] = {
      ...second,
      quota: { ...second.quota, failure: 'timeout', failures: 1 },
    };
    await openDialog(snapshot);

    const alice = within(card(first.email));
    expect(alice.getByText(/最近一次登录校验未通过/)).toBeInTheDocument();
    expect(alice.getByRole('button', { name: '刷新' })).toBeInTheDocument();
    expect(alice.getByRole('button', { name: '重新登录' })).toBeInTheDocument();

    const bob = within(card(second.email));
    expect(bob.getByText(/代理或网络连接超时/)).toBeInTheDocument();
    expect(bob.getByRole('button', { name: '刷新' })).toBeInTheDocument();
  });

  it('always offers per-card refresh and shows verify button when ineligible has verify_url', async () => {
    const snapshot = sampleSnapshot();
    const verifyUrl = 'https://accounts.google.com/v3/signin/continue?plt=xyz';
    snapshot.accounts.push(
      account('verify@gmail.com', {
        quota: { state: 'ineligible', verify_url: verifyUrl },
      }),
    );
    const { bridge, user } = await openDialog(snapshot);
    const openUrl = vi.spyOn(bridge, 'openUrl');

    // Healthy account still has its own per-card refresh button.
    expect(within(card('alice@gmail.com')).getByRole('button', { name: '刷新' })).toBeInTheDocument();

    const verifyCard = within(card('verify@gmail.com'));
    expect(verifyCard.getByText(/Google 要求先完成账号验证/)).toBeInTheDocument();
    await user.click(verifyCard.getByRole('button', { name: '去验证' }));
    expect(openUrl).toHaveBeenCalledWith(verifyUrl);
  });

  it('closes with the done button', async () => {
    useUi.getState().open({ kind: 'accounts' });
    const { user } = await openDialog();

    await user.click(screen.getByRole('button', { name: '完成' }));

    expect(useUi.getState().dialogs).toEqual([]);
  });

  it('shows the network proxy and lets it be chosen from here', async () => {
    const { bridge, user } = await openDialog();

    expect(await screen.findByText('跟随系统网络环境')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: '设置代理' }));
    await user.click(screen.getByRole('radio', { name: /自动识别/ }));
    await user.click(screen.getByRole('button', { name: '应用' }));

    await waitFor(() => {
      expect(bridge.controls.proxy().mode).toBe('auto');
    });
    expect(await screen.findByText('自动识别 · 没有找到代理')).toBeInTheDocument();
  });

  it('orders the cards by weekly reset time when toggled and remembers the choice', async () => {
    const withWeeklyReset = (email: string, pct: number, hours: number) => {
      const reset = new Date(Date.now() + hours * 3_600_000).toISOString();
      return account(email, {
        quota: {
          state: 'ok',
          checked_at: Date.now() / 1000,
          buckets: {
            gw: { pct, reset },
            g5: { pct, reset },
            cw: { pct, reset },
            c5: { pct, reset },
          },
        },
      });
    };
    const { user } = await openDialog({
      slot_email: null,
      accounts: [
        withWeeklyReset('full-later@gmail.com', 100, 72),
        withWeeklyReset('low-soon@gmail.com', 10, 2),
      ],
    });
    const follows = (first: string, second: string) =>
      Boolean(card(first).compareDocumentPosition(card(second)) & Node.DOCUMENT_POSITION_FOLLOWING);
    const toggle = screen.getByRole('button', { name: '按周限时间排序' });
    expect(toggle).toHaveTextContent('按周限排序');
    expect(follows('full-later@gmail.com', 'low-soon@gmail.com')).toBe(true);

    await user.click(toggle);

    expect(follows('low-soon@gmail.com', 'full-later@gmail.com')).toBe(true);
    expect(localStorage.getItem('agy.accountSort')).toBe('"weekly"');
  });

  it('lists the accounts with quota left before the ones without', async () => {
    await openDialog({
      slot_email: null,
      accounts: [
        account('spent@gmail.com', { quota: quotaOf({ gw: 0, g5: 0, cw: 0, c5: 0 }) }),
        account('login@gmail.com', { quota: { state: 'auth_failed' } }),
        account('fine@gmail.com'),
      ],
    });

    const follows = (first: string, second: string) =>
      Boolean(card(first).compareDocumentPosition(card(second)) & Node.DOCUMENT_POSITION_FOLLOWING);
    expect(follows('fine@gmail.com', 'spent@gmail.com')).toBe(true);
    expect(follows('spent@gmail.com', 'login@gmail.com')).toBe(true);
  });
});

describe('locating an account', () => {
  const scroll = vi.fn();
  beforeEach(() => {
    scroll.mockReset();
    Object.defineProperty(HTMLElement.prototype, 'scrollIntoView', {
      configurable: true,
      writable: true,
      value: scroll,
    });
  });
  afterEach(() => {
    Reflect.deleteProperty(HTMLElement.prototype, 'scrollIntoView');
    vi.unstubAllGlobals();
    vi.useRealTimers();
  });

  it('scrolls to the account asked for and highlights it', async () => {
    await openDialog(sampleSnapshot(), 'bob.work@gmail.com');

    expect(card('bob.work@gmail.com')).toHaveClass('is-located');
    expect(card('alice@gmail.com')).not.toHaveClass('is-located');
    expect(scroll).toHaveBeenCalledTimes(1);
    expect(scroll).toHaveBeenCalledWith({ block: 'start', behavior: 'smooth' });
  });

  it('does not scroll or highlight when opened without an account', async () => {
    await openDialog();

    expect(scroll).not.toHaveBeenCalled();
    expect(card('alice@gmail.com')).not.toHaveClass('is-located');
    expect(card('bob.work@gmail.com')).not.toHaveClass('is-located');
  });

  it('fades the highlight after a moment', async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
    await openDialog(sampleSnapshot(), 'bob.work@gmail.com');
    expect(card('bob.work@gmail.com')).toHaveClass('is-located');

    act(() => {
      vi.advanceTimersByTime(2600);
    });

    expect(card('bob.work@gmail.com')).not.toHaveClass('is-located');
  });

  it('jumps without smooth scrolling when reduced motion is preferred', async () => {
    vi.stubGlobal('matchMedia', vi.fn().mockReturnValue({ matches: true }));
    await openDialog(sampleSnapshot(), 'bob.work@gmail.com');

    expect(scroll).toHaveBeenCalledWith({ block: 'start', behavior: 'auto' });
  });

  it('follows the account again if a background refresh reorders the list while located', async () => {
    const low = account('low@gmail.com', { quota: quotaOf({ gw: 0, g5: 0, cw: 10, c5: 10 }) });
    const high = account('high@gmail.com', { quota: quotaOf({ gw: 90, g5: 90, cw: 90, c5: 90 }) });
    await openDialog({ slot_email: null, accounts: [low, high] }, 'high@gmail.com');
    expect(scroll).toHaveBeenCalledTimes(1);

    act(() => {
      useAccounts.setState({
        snapshot: {
          slot_email: null,
          accounts: [
            account('low@gmail.com', { quota: quotaOf({ gw: 100, g5: 100, cw: 100, c5: 100 }) }),
            high,
          ],
        },
      });
    });

    expect(scroll).toHaveBeenCalledTimes(2);
    expect(card('high@gmail.com')).toHaveClass('is-located');
  });

  it('passes the focus from the dialog stack through DialogHost', async () => {
    installBridge();
    await useAccounts.getState().load();
    useUi.getState().open({ kind: 'accounts', focus: 'bob.work@gmail.com' });
    render(<DialogHost />);

    expect(card('bob.work@gmail.com')).toHaveClass('is-located');
    expect(scroll).toHaveBeenCalledWith({ block: 'start', behavior: 'smooth' });
  });
});
