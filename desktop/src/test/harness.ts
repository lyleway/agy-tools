import { onTestFinished, vi } from 'vitest';
import { setBridge } from '../bridge';
import { createMockBridge } from '../bridge/mock';
import type { MockBridge, MockOptions } from '../bridge/mock-types';
import { useAccounts } from '../state/accounts';
import { useAppAuto } from '../state/appAuto';
import { useMigration } from '../state/migration';
import { useProxy } from '../state/proxy';
import { useSessions } from '../state/sessions';
import { useTerminal } from '../state/terminal';
import { useUi } from '../state/ui';
import { useUsage } from '../state/usage';
import { forgetTerminals } from './fakeTerminal';

let installed: MockBridge | undefined;

/** Makes a simulated backend the one the app talks to. */
export function installBridge(options?: MockOptions): MockBridge {
  installed?.controls.dispose();
  installed = createMockBridge(options);
  setBridge(installed);
  return installed;
}

/** Puts the app back to how a fresh launch finds it. */
export function resetApp(): void {
  installed?.controls.dispose();
  installed = undefined;
  localStorage.clear();
  forgetTerminals();
  useUi.setState(useUi.getInitialState(), true);
  useAccounts.setState(useAccounts.getInitialState(), true);
  useAppAuto.setState(useAppAuto.getInitialState(), true);
  useSessions.setState(useSessions.getInitialState(), true);
  useTerminal.setState(useTerminal.getInitialState(), true);
  useMigration.setState(useMigration.getInitialState(), true);
  useProxy.setState(useProxy.getInitialState(), true);
  useUsage.setState(useUsage.getInitialState(), true);
}

/** Makes the app believe it runs on a Mac for the rest of the test. */
export function pretendToBeOnMac(): void {
  const platform = vi.spyOn(navigator, 'platform', 'get').mockReturnValue('MacIntel');
  onTestFinished(() => {
    platform.mockRestore();
  });
}
