/**
 * [INPUT]
 * - bridge::getBridge (POS: 后端桥入口)
 * - domain/migration::MigrationPlan, MigrationUndone (POS: 从 agy-bar 迁移)
 * - state/accounts::useAccounts (POS: 账号状态)
 * - state/prefs::loadMigrationDeclined, saveMigrationDeclined (POS: 本地偏好)
 * - state/terminal::useTerminal (POS: 终端设置)
 * - state/ui::errorMessage, useUi (POS: 界面状态)
 * [OUTPUT]
 * - useMigration: 从 agy-bar 迁移的状态仓库
 * - MigrationPhase: 迁移对话框所处的阶段
 * [POS] 从 agy-bar 迁移。启动时看一眼这台电脑上 agy-bar 留下了什么（有值得迁移的就提示，用户可以选不再
 *       提示）；对话框里先预览、再迁移或撤销，每一步的结局都如实说；迁移失败时，只有确实留下了可撤销的
 *       改动才提供撤销。
 */

import { create } from 'zustand';
import { getBridge } from '../bridge';
import type { MigrationPlan, MigrationUndone } from '../domain/migration';
import { useAccounts } from './accounts';
import { loadMigrationDeclined, saveMigrationDeclined } from './prefs';
import { useTerminal } from './terminal';
import { errorMessage, useUi } from './ui';

export type MigrationPhase =
  | { kind: 'loading' }
  | { kind: 'plan'; plan: MigrationPlan }
  /** `keychain`: logins held by the keychain are being read, which macOS may ask about. */
  | { kind: 'running'; doing: 'migrate' | 'undo'; keychain: boolean }
  | { kind: 'done'; plan: MigrationPlan }
  | { kind: 'undone'; result: MigrationUndone }
  /** `undoable`: the failed run left changes that can still be undone. */
  | { kind: 'failed'; message: string; undoable: boolean };

interface MigrationState {
  /** What the latest look at agy-bar's leftovers found; null until there was one. */
  seen: MigrationPlan | null;
  /** The user asked not to be offered the move again. */
  declined: boolean;
  phase: MigrationPhase;
  /** Bring the accounts over and leave agy-bar as it is. */
  accountsOnly: boolean;
  /** Looks again at what agy-bar left. Changes nothing and never asks the keychain. */
  check: () => Promise<void>;
  decline: () => void;
  /** The dialog opened: works out what a full move would do. */
  begin: () => Promise<void>;
  choose: (accountsOnly: boolean) => Promise<void>;
  run: () => Promise<void>;
  undo: () => Promise<void>;
}

export const useMigration = create<MigrationState>()((set, get) => {
  /** Only the newest preview may show: a slower, older one must not overwrite it. */
  let latest = 0;

  const preview = async (accountsOnly: boolean): Promise<void> => {
    const ticket = ++latest;
    set({ phase: { kind: 'loading' } });
    try {
      const plan = await getBridge().migrationPreview(accountsOnly);
      if (ticket === latest) set({ phase: { kind: 'plan', plan } });
    } catch (error) {
      if (ticket === latest) {
        set({ phase: { kind: 'failed', message: errorMessage(error), undoable: false } });
      }
    }
  };

  /** The migration that could be undone now; empty when there is none. */
  const undoableNow = async (): Promise<string> => {
    try {
      return (await getBridge().migrationPreview(false)).undoable;
    } catch {
      return '';
    }
  };

  /** A move or an undo changes the accounts, the terminal setup and what is left to move. */
  const settle = async (): Promise<void> => {
    await Promise.all([useAccounts.getState().reload(), useTerminal.getState().load()]);
    await get().check();
  };

  return {
    seen: null,
    declined: loadMigrationDeclined(),
    phase: { kind: 'loading' },
    accountsOnly: false,

    check: async () => {
      try {
        set({ seen: await getBridge().migrationPreview(false) });
      } catch {
        // Not a Mac with agy-bar, or the core cannot look: there is nothing to offer.
        set({ seen: null });
      }
    },

    decline: () => {
      saveMigrationDeclined(true);
      set({ declined: true });
      useUi.getState().notify('好的，想迁移时，在「终端设置」里随时可以开始', 'info');
    },

    begin: () => {
      set({ accountsOnly: false });
      return preview(false);
    },

    choose: (accountsOnly) => {
      set({ accountsOnly });
      return preview(accountsOnly);
    },

    run: async () => {
      const { phase, accountsOnly } = get();
      if (phase.kind !== 'plan') return;
      const { plan } = phase;
      latest += 1;
      set({
        phase: {
          kind: 'running',
          doing: 'migrate',
          keychain: plan.accounts.some((item) => item.action === 'pending'),
        },
      });
      try {
        set({ phase: { kind: 'done', plan: await getBridge().migrationApply(accountsOnly) } });
        // Whoever left agy-bar in place on purpose has decided: it is not offered again.
        if (accountsOnly) {
          saveMigrationDeclined(true);
          set({ declined: true });
        }
      } catch (error) {
        // A failed run says only that it failed. It left something to undo if the migration
        // that can be undone now is a new one.
        const now = await undoableNow();
        set({
          phase: {
            kind: 'failed',
            message: errorMessage(error),
            undoable: now !== '' && now !== plan.undoable,
          },
        });
      }
      await settle();
    },

    undo: async () => {
      latest += 1;
      set({ phase: { kind: 'running', doing: 'undo', keychain: false } });
      try {
        set({ phase: { kind: 'undone', result: await getBridge().migrationRollback() } });
      } catch (error) {
        set({
          phase: {
            kind: 'failed',
            message: errorMessage(error),
            undoable: (await undoableNow()) !== '',
          },
        });
      }
      await settle();
    },
  };
});
