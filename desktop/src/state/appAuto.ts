/**
 * [INPUT]
 * - bridge::AppAutoEvent, getBridge (POS: 后端桥入口)
 * - domain/rotation::withAppAutoGroup (POS: 轮换分组)
 * - state/accounts::useAccounts (POS: 账号状态)
 * - state/ui::errorMessage, useUi (POS: 界面状态)
 * [OUTPUT]
 * - useAppAuto: 桌面应用自动换号状态仓库
 * [POS] 桌面应用自动换号。选定的分组决定后台任务是否运行：选了就启动，清除或分组没了就停止；任务
 *       意外结束会按递增的间隔重启，并在一连串失败里只提示第一次；换了号、或该换却没有账号可换的
 *       提示都弹给用户。
 */

import { create } from 'zustand';
import { getBridge } from '../bridge';
import type { AppAutoEvent } from '../bridge';
import { withAppAutoGroup } from '../domain/rotation';
import { useAccounts } from './accounts';
import { errorMessage, useUi } from './ui';

/** A task that ended by itself starts again after this long; each quick failure doubles it. */
const RESTART_AFTER_MS = 30_000;
const RESTART_AFTER_MAX_MS = 600_000;
/** A task that ran this long was healthy: its end starts the waits over. */
const HEALTHY_AFTER_MS = 120_000;
const STOPPED_MESSAGE = 'Antigravity 自动换号意外停止了，稍后会自动重试';

interface AppAutoState {
  /** Whether a newly chosen group is being saved. */
  saving: boolean;
  /** Whether the background task runs, as far as the backend has told. */
  running: boolean;
  /** Epoch milliseconds the running task was started at. */
  startedAt: number;
  /** How long a task that ended too soon waits before starting again. */
  wait: number;
  /** The task is being stopped only to start over. */
  restartAtExit: boolean;
  retryTimer: ReturnType<typeof setTimeout> | null;
  /**
   * Chooses the rotation group the Antigravity app switches within by itself; an empty name turns
   * that off. Resolves with whether it was saved; a refusal is already shown to the user.
   */
  setGroup: (group: string) => Promise<boolean>;
  /** Makes the background task match the chosen group: running with one, stopped without. */
  sync: () => void;
  /** Starts the task over so that it works with settings that changed, such as the proxy. */
  restart: () => void;
  handleEvent: (event: AppAutoEvent) => void;
}

export const useAppAuto = create<AppAutoState>()((set, get) => {
  const wanted = () => useAccounts.getState().snapshot?.app_auto_group !== undefined;

  const clearRetry = () => {
    const { retryTimer } = get();
    if (retryTimer !== null) {
      clearTimeout(retryTimer);
      set({ retryTimer: null });
    }
  };

  const retryLater = () => {
    clearRetry();
    const { wait } = get();
    set({
      wait: Math.min(wait * 2, RESTART_AFTER_MAX_MS),
      retryTimer: setTimeout(() => {
        set({ retryTimer: null });
        void start();
      }, wait),
    });
  };

  const stop = () => {
    clearRetry();
    if (get().running) void getBridge().stopAppAuto().catch(() => undefined);
  };

  const start = async (): Promise<void> => {
    clearRetry();
    if (get().running || !wanted()) return;
    set({ running: true, startedAt: Date.now() });
    try {
      await getBridge().startAppAuto();
      // The group may have been cleared while the task was starting.
      if (!wanted()) stop();
    } catch (error) {
      set({ running: false });
      useUi.getState().notify(errorMessage(error), 'error');
      retryLater();
    }
  };

  const ended = () => {
    const { restartAtExit, startedAt } = get();
    set({ running: false, restartAtExit: false });
    if (!wanted()) return;
    if (restartAtExit) {
      void start();
      return;
    }
    if (Date.now() - startedAt >= HEALTHY_AFTER_MS) set({ wait: RESTART_AFTER_MS });
    // Told at the first failure of a streak, so that a task that keeps failing is not silent
    // and not a nuisance either.
    if (get().wait === RESTART_AFTER_MS) useUi.getState().notify(STOPPED_MESSAGE, 'error');
    retryLater();
  };

  return {
    saving: false,
    running: false,
    startedAt: 0,
    wait: RESTART_AFTER_MS,
    restartAtExit: false,
    retryTimer: null,

    setGroup: async (group) => {
      set({ saving: true });
      try {
        const chosen = await getBridge().setAppAutoGroup(group);
        useAccounts.setState((state) =>
          state.snapshot ? { snapshot: withAppAutoGroup(state.snapshot, chosen) } : state,
        );
        set({ wait: RESTART_AFTER_MS });
        get().sync();
        return true;
      } catch (error) {
        useUi.getState().notify(errorMessage(error), 'error');
        return false;
      } finally {
        set({ saving: false });
      }
    },

    sync: () => {
      if (wanted()) void start();
      else stop();
    },

    restart: () => {
      if (!get().running) return;
      set({ restartAtExit: true });
      stop();
    },

    handleEvent: (event) => {
      switch (event.event) {
        case 'switched':
          useUi.getState().notify(event.message, 'success');
          void useAccounts.getState().reload();
          break;
        case 'stuck':
          useUi.getState().notify(event.message, 'error');
          break;
        case 'exit':
          ended();
          break;
      }
    },
  };
});
