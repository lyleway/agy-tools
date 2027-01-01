import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { sampleSnapshot } from '../bridge/mock-data';
import { AccountsDialog } from '../components/dialogs/AccountsDialog';
import { useAccounts } from '../state/accounts';
import { installBridge } from './harness';

export async function openDialog(snapshot = sampleSnapshot(), focus?: string) {
  const bridge = installBridge({ snapshot });
  await useAccounts.getState().load();
  render(<AccountsDialog inert={false} focus={focus} />);
  return { bridge, user: userEvent.setup() };
}

export const card = (email: string): HTMLElement => {
  const item = screen.getByText(email).closest('li');
  if (!item) throw new Error(`no card for ${email}`);
  return item;
};
