import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { vi } from 'vitest';
import type { MockBridge } from '../bridge/mock-types';
import { useAccounts } from '../state/accounts';
import { useProxy } from '../state/proxy';
import { useUi } from '../state/ui';
import type { SessionPreset } from '../state/ui';
import { NewSessionDialog } from '../components/dialogs/NewSessionDialog';
import { installBridge } from './harness';

type BridgeOptions = Parameters<typeof installBridge>[0];

export async function prepare(options?: BridgeOptions) {
  const bridge = installBridge(options);
  await useAccounts.getState().load();
  await useProxy.getState().load();
  useUi.getState().setHome('/Users/me');
  return bridge;
}

export function show(bridge: MockBridge, preset?: SessionPreset) {
  useUi.getState().open({ kind: 'new-session', preset });
  render(<NewSessionDialog preset={preset} inert={false} />);
  return { bridge, user: userEvent.setup(), create: vi.spyOn(bridge, 'createSession') };
}

export async function openDialog(preset?: SessionPreset, options?: BridgeOptions) {
  return show(await prepare(options), preset);
}

export const modelBox = () => screen.getByRole('combobox', { name: '模型' });
export const option = (name: string | RegExp) => screen.queryByRole('option', { name });
export const radio = (email: string) =>
  screen.getByRole('radio', { name: new RegExp(email.replaceAll('.', '\\.')) });
export const start = () => screen.getByRole('button', { name: '开始会话' });
