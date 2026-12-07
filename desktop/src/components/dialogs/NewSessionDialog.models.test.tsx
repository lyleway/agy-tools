import { screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { GEMINI_4_LIST, account } from '../../bridge/mock-data';
import { saveLaunch } from '../../state/prefs';
import { resetApp } from '../../test/harness';
import { modelBox, openDialog, option, radio, start } from '../../test/newSessionDialog';

vi.mock('../../terminal/managed', () => import('../../test/fakeTerminal'));

beforeEach(() => {
  resetApp();
});

describe('the model choice of the new-session dialog', () => {
  it('shows both quota pools at once and dims the inactive pool once a model family is chosen', async () => {
    const { user } = await openDialog();
    const bob = radio('bob.work@gmail.com');
    expect(bob).toHaveTextContent('Gemini12%');
    expect(bob).toHaveTextContent('Claude54%');
    expect(screen.queryByText(/选「默认模型」时/)).not.toBeInTheDocument();
    expect(bob.querySelectorAll('.choice__quota.is-dimmed')).toHaveLength(0);

    await user.selectOptions(screen.getByRole('combobox', { name: '模型' }), 'Claude Sonnet 4.6 (Thinking)');

    const dimmed = bob.querySelectorAll('.choice__quota.is-dimmed');
    expect(dimmed).toHaveLength(1);
    expect(dimmed[0]).toHaveTextContent('Gemini12%');
  });

  it('says which models share the quota of the one chosen, and nothing for the default', async () => {
    const { user } = await openDialog();
    const choose = (id: string) => user.selectOptions(screen.getByRole('combobox', { name: '模型' }), id);
    expect(screen.queryByText(/共用额度的模型/)).not.toBeInTheDocument();

    // Auto rotation starts on an account that can run the model: only bob can run Claude 4.6,
    // and alice has the most Gemini left.
    await choose('Claude Opus 4.6 (Thinking)');
    expect(
      screen.getByText('共用额度的模型：Claude Sonnet 4.6、Claude Opus 4.6、GPT-OSS 120B'),
    ).toBeInTheDocument();
    await choose('Gemini 3.8 Flash');
    expect(
      screen.getByText(
        '共用额度的模型：Gemini 4 Neon、Gemini 4 Carbon、Gemini 4 Hydrogen、Orchestrator (Neon)、Gemini 3.8 Flash',
      ),
    ).toBeInTheDocument();
    await choose('');
    expect(screen.queryByText(/共用额度的模型/)).not.toBeInTheDocument();
  });

  it('names the shared models of the account chosen, never a pool of every account’s', async () => {
    const { user } = await openDialog();
    await user.selectOptions(modelBox(), 'Gemini 3.8 Flash');

    await user.click(radio('bob.work@gmail.com'));
    expect(screen.getByText('共用额度的模型：Gemini 4 Hydrogen、Gemini 3.8 Flash')).toBeInTheDocument();
    await user.click(radio('alice@gmail.com'));
    expect(screen.getByText(/共用额度的模型：Gemini 4 Neon/)).toBeInTheDocument();
  });

  it('offers the models the account chosen can run, and for a group those of its accounts', async () => {
    const { user } = await openDialog();

    // The Pro group covers alice and bob (carol is in no group, dave cannot sign in).
    expect(option('Gemini 4 Neon · 仅 1 个账号')).toBeInTheDocument();
    expect(option('Claude Sonnet 4.6 (Thinking) · 仅 1 个账号')).toBeInTheDocument();
    expect(option('Gemini 3.8 Flash')).toBeInTheDocument();

    await user.click(radio('bob.work@gmail.com'));
    expect(option(/Gemini 4 Neon/)).not.toBeInTheDocument();
    expect(option('Claude Sonnet 4.6 (Thinking)')).toBeInTheDocument();

    await user.click(radio('alice@gmail.com'));
    expect(option('Gemini 4 Neon')).toBeInTheDocument();
    expect(option(/Claude Sonnet 4\.6/)).not.toBeInTheDocument();
  });

  it('starts auto rotation on an account that can run the model', async () => {
    const { user } = await openDialog();
    expect(radio('alice@gmail.com')).toBeEnabled();
    expect(screen.getByText('从 alice 开始，额度用完自动换下一个')).toBeInTheDocument();

    await user.selectOptions(modelBox(), 'Claude Opus 4.6 (Thinking)');

    expect(screen.getByText('从 bob.work 开始，额度用完自动换下一个')).toBeInTheDocument();
  });

  it('warns that a model few accounts offer cannot follow the session to another account', async () => {
    const { user } = await openDialog();

    await user.selectOptions(modelBox(), 'Gemini 4 Neon');
    expect(screen.getByText(/只有 1 个账号支持这个模型/)).toBeInTheDocument();

    await user.selectOptions(modelBox(), 'Gemini 3.8 Flash');
    expect(screen.queryByText(/只有 1 个账号支持这个模型/)).not.toBeInTheDocument();

    await user.click(radio('alice@gmail.com'));
    await user.selectOptions(modelBox(), 'Gemini 4 Neon');
    expect(screen.queryByText(/只有 1 个账号支持这个模型/)).not.toBeInTheDocument();
  });

  it('falls back to the default model, and says so, when the account picked cannot run the model', async () => {
    const { user, create } = await openDialog();
    await user.selectOptions(modelBox(), 'Gemini 4 Neon');

    await user.click(radio('bob.work@gmail.com'));

    expect(modelBox()).toHaveValue('');
    expect(screen.getByText('「Gemini 4 Neon (Medium)」在 bob.work 上不能用，已改用默认模型。')).toBeInTheDocument();
    await user.click(start());
    await waitFor(() => {
      expect(create).toHaveBeenCalledWith(
        expect.objectContaining({ account: 'bob.work@gmail.com', model: '' }),
        expect.any(Function),
      );
    });
  });

  it('does not bring the model back when the first account is picked again', async () => {
    const { user } = await openDialog();
    await user.selectOptions(modelBox(), 'Gemini 4 Neon');
    await user.click(radio('bob.work@gmail.com'));

    await user.click(radio('alice@gmail.com'));

    expect(modelBox()).toHaveValue('');
  });

  it('drops that note as soon as the model or the account is changed on purpose', async () => {
    const { user } = await openDialog();
    await user.selectOptions(modelBox(), 'Gemini 4 Neon');
    await user.click(radio('bob.work@gmail.com'));
    expect(screen.getByText(/已改用默认模型/)).toBeInTheDocument();

    await user.selectOptions(modelBox(), 'Claude Sonnet 4.6 (Thinking)');
    expect(screen.queryByText(/已改用默认模型/)).not.toBeInTheDocument();
  });

  it('falls back the same way when the accounts of a group cannot run the model', async () => {
    const snapshot = {
      slot_email: null,
      accounts: [
        account('alice@gmail.com', { rotation_group: null, available_models: GEMINI_4_LIST }),
        account('bob.work@gmail.com'),
        account('carol@gmail.com'),
      ],
    };
    const { user } = await openDialog(undefined, { snapshot });
    await user.click(radio('alice@gmail.com'));
    await user.selectOptions(modelBox(), 'Gemini 4 Neon');

    await user.click(screen.getByRole('radio', { name: /自动轮换/ }));

    expect(modelBox()).toHaveValue('');
    expect(screen.getByText('「Gemini 4 Neon (Medium)」在 分组「Pro」的账号上不能用，已改用默认模型。')).toBeInTheDocument();
  });

  it('says so, and offers only the default model, while an account’s models are not known', async () => {
    const snapshot = {
      slot_email: null,
      accounts: [
        account('bob.work@gmail.com', { quota: { state: 'timeout' } }),
        account('carol@gmail.com', { quota: { state: 'timeout' } }),
      ],
    };
    const { user } = await openDialog(undefined, { snapshot });

    expect(screen.getByText('暂时读取不到可选的模型，先使用默认模型。')).toBeInTheDocument();
    expect(screen.getAllByRole('option').map((item) => item.textContent)).toEqual(['默认模型']);

    await user.click(radio('bob.work@gmail.com'));
    expect(screen.getByText('暂时读取不到 bob.work 能用的模型，先使用默认模型。')).toBeInTheDocument();
  });

  it('does not guess the shared models before agy has named them', async () => {
    const unlisted = { slot_email: null, accounts: [account('alice@gmail.com', { quota: { state: 'ok' } })] };
    const { user } = await openDialog(undefined, { snapshot: unlisted });

    await user.selectOptions(screen.getByRole('combobox', { name: '模型' }), 'Claude Sonnet 4.6 (Thinking)');

    expect(screen.queryByText(/共用额度的模型/)).not.toBeInTheDocument();
  });

  it('starts with the default model when the account no longer runs the one chosen last time', async () => {
    saveLaunch({ cwd: '/Users/me/work', account: 'bob.work@gmail.com', model: 'gemini-4-neon-high' });

    await openDialog();

    expect(radio('bob.work@gmail.com')).toBeChecked();
    expect(modelBox()).toHaveValue('');
    expect(screen.queryByText(/已改用默认模型/)).not.toBeInTheDocument();
  });

  it('lets the user pick thinking depth separately and preserves depth across models', async () => {
    const { user, create } = await openDialog();
    expect(screen.queryByRole('combobox', { name: '思考深度' })).not.toBeInTheDocument();

    await user.selectOptions(modelBox(), 'Gemini 4 Neon');
    const depthBox = screen.getByRole('combobox', { name: '思考深度' });
    expect(depthBox).toHaveValue('gemini-4-neon-medium');

    await user.selectOptions(depthBox, 'gemini-4-neon-xhigh');
    expect(depthBox).toHaveValue('gemini-4-neon-xhigh');

    await user.selectOptions(modelBox(), 'Gemini 4 Hydrogen');
    expect(screen.getByRole('combobox', { name: '思考深度' })).toHaveValue('gemini-4-hydrogen-xhigh');

    await user.click(start());
    await waitFor(() => {
      expect(create).toHaveBeenCalledWith(
        expect.objectContaining({ model: 'gemini-4-hydrogen-xhigh' }),
        expect.any(Function),
      );
    });
  });
});
