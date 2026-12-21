import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it } from 'vitest';
import { noAgyBar, sampleMigration } from '../bridge/mock-setup';
import { useMigration } from '../state/migration';
import { loadMigrationDeclined } from '../state/prefs';
import { useUi } from '../state/ui';
import { installBridge, resetApp } from '../test/harness';
import { DialogHost } from './DialogHost';
import { MigrationBanner } from './MigrationBanner';

async function show(agyBar = sampleMigration()) {
  installBridge({ agyBar });
  await useMigration.getState().check();
  render(
    <>
      <MigrationBanner />
      <DialogHost />
    </>,
  );
  return userEvent.setup();
}

const banner = () => screen.queryByRole('status');

beforeEach(() => {
  resetApp();
});

describe('the offer to move from agy-bar', () => {
  it('names the accounts that can come over, and opens the plan', async () => {
    const user = await show();

    expect(banner()).toHaveTextContent('发现 agy-bar，有 3 个账号可以带过来。迁移到 agy管家 之后，只用它就够了。');

    await user.click(screen.getByRole('button', { name: '查看并迁移' }));

    expect(await screen.findByRole('dialog', { name: '从 agy-bar 迁移' })).toBeInTheDocument();
  });

  it('can be turned off for good, and the user is told where to find it later', async () => {
    const user = await show();

    await user.click(screen.getByRole('button', { name: '不再提示' }));

    expect(banner()).toBeNull();
    expect(loadMigrationDeclined()).toBe(true);
    expect(useUi.getState().toasts.map((toast) => toast.message)).toEqual([
      '好的，想迁移时，在「终端设置」里随时可以开始',
    ]);
  });

  it('stays away once the user said so', async () => {
    useMigration.setState({ declined: true });
    await show();

    expect(banner()).toBeNull();
  });

  it('is not made where agy-bar left nothing', async () => {
    await show(noAgyBar());

    expect(banner()).toBeNull();
  });

  it('is not made once the move is done', async () => {
    const bridge = installBridge({ agyBar: sampleMigration() });
    await bridge.migrationApply(false);
    await useMigration.getState().check();
    render(<MigrationBanner />);

    expect(banner()).toBeNull();
  });

  it('does not count accounts when there are none to bring', async () => {
    await show(sampleMigration({ accounts: [] }));

    expect(banner()).toHaveTextContent('发现 agy-bar。迁移到 agy管家 之后，只用它就够了。');
  });
});
