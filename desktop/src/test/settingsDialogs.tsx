import { act, render } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import type { MockOptions } from '../bridge/mock-types';
import { DialogHost } from '../components/DialogHost';
import { openMigration, openTerminalSettings } from '../state/commands';
import { installBridge } from './harness';

/** The dialogs of the terminal settings and the move from agy-bar, on a simulated machine. */
export function showDialogs(options: MockOptions = {}) {
  const bridge = installBridge(options);
  render(<DialogHost />);
  return { bridge, user: userEvent.setup() };
}

export function openTerminal(): void {
  act(() => {
    openTerminalSettings();
  });
}

export function openMigrationWizard(): void {
  act(() => {
    openMigration();
  });
}
