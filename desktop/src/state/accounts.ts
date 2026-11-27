/**
 * [INPUT]
 * - bridge::getBridge, RefreshEvent (POS: 后端桥入口)
 * - domain/palette::assignColors, ColorAssignments (POS: 账号配色)
 * - domain/quota::hasDueAccount, healthOf, needsAutoRefresh, staleReason (POS: 额度读取与自动选号)
 * - domain/region::countryPageUrl (POS: 账号地区)
 * - domain/types::Account, AccountsSnapshot (POS: 领域类型)
 * - state/prefs::loadColors, saveColors (POS: 本地偏好)
 * - state/ui::errorMessage, useUi (POS: 界面状态)
 * [OUTPUT]
 * - useAccounts: 账号状态仓库
 * - accountOf: 按邮箱取账号
 * - isWindowActive: 当前窗口是否处于前台可见且聚焦状态
 * [POS] 账号状态。账号快照、账号颜色与额度刷新进度；刷新、轮换开关、移除账号都经桥完成。
 */

import { create } from 'zustand';
import { getBridge } from '../bridge';
import type { RefreshEvent } from '../bridge';
import { localPart } from '../domain/format';
import { assignColors } from '../domain/palette';
import type { ColorAssignments } from '../domain/palette';
import { hasDueAccount, healthOf, needsAutoRefresh, staleReason } from '../domain/quota';
import { countryPageUrl } from '../domain/region';
import { traySummary } from '../domain/tray';
import type { Account, AccountsSnapshot } from '../domain/types';
import { loadColors, saveColors } from './prefs';
import { errorMessage, useUi } from './ui';

/** A refresh that gave way to a session starting is tried again after this long. */
const RETRY_AFTER_YIELD_MS = 20_000;
/** Coalesces rapid concurrent-probe `progress` bursts into a single inventory read. */
const PROGRESS_RELOAD_DEBOUNCE_MS = 120;

interface RefreshProgress {
  position: number;
  total: number;
  targetEmail?: string;
}

interface AccountsState {
  snapshot: AccountsSnapshot | null;
  colors: ColorAssignments;
  refresh: RefreshProgress | null;
  /** Epoch milliseconds of the last finished refresh. */
  refreshedAt: number;
  load: () => Promise<void>;
  reload: () => Promise<void>;
  refreshQuota: (force?: boolean, email?: string) => Promise<void>;
  handleRefresh: (event: RefreshEvent) => void;
  setRotation: (email: string, enabled: boolean) => Promise<void>;
  remove: (email: string) => Promise<void>;
  /** Opens Google's page naming the country the account is associated with. */
  openCountryPage: (email: string) => Promise<void>;
  syncTray: () => void;
}

export function accountOf(snapshot: AccountsSnapshot | null, email: string): Account | undefined {
  return snapshot?.accounts.find((account) => account.email === email);
}

/** Auto refreshes run only while the current window is visible and focused. */
export function isWindowActive(): boolean {
  if (typeof document === 'undefined') return true;
  if (document.hidden) return false;
  return typeof document.hasFocus !== 'function' || document.hasFocus();
}

function reportRefreshOutcome(accounts: readonly Account[], exitCode: number | null): void {
  const ui = useUi.getState();
  const relogin = accounts.filter(
    (account) => healthOf(account) === 'login' || staleReason(account.quota)?.suggestRelogin === true,
  );
  if (relogin.length > 0) {
    const names = relogin.map((account) => localPart(account.email)).join('、');
    ui.notify(`账号登录已失效（${names}），请到账号管理重新登录`, 'error');
    return;
  }
  const failed = accounts.filter(
    (account) => healthOf(account) === 'unreachable' || staleReason(account.quota) !== null,
  );
  if (failed.length > 0) {
    const names = failed.map((account) => localPart(account.email)).join('、');
    ui.notify(`部分账号额度刷新失败（${names}），请检查网络或代理`, 'error');
    return;
  }
  if (exitCode !== null && exitCode !== 0) {
    ui.notify('刷新额度没有成功，请检查网络后重试', 'error');
    return;
  }
  ui.notify('已刷新全部账号额度', 'success');
}

export const useAccounts = create<AccountsState>()((set, get) => {
  let manualRefresh = false;
  let yieldedRefresh = false;
  let yieldRetryTimer: ReturnType<typeof setTimeout> | null = null;
  let reloadTimer: ReturnType<typeof setTimeout> | null = null;
  let reloadInFlight: Promise<void> | null = null;
  let reloadQueued = false;

  const clearYieldRetry = () => {
    if (yieldRetryTimer !== null) {
      clearTimeout(yieldRetryTimer);
      yieldRetryTimer = null;
    }
  };

  const clearReloadTimer = () => {
    if (reloadTimer !== null) {
      clearTimeout(reloadTimer);
      reloadTimer = null;
    }
  };

  const hasQueuedReload = (): boolean => reloadQueued;

  const runReload = async (): Promise<void> => {
    if (reloadInFlight !== null) {
      reloadQueued = true;
      await reloadInFlight;
      return;
    }
    reloadInFlight = (async () => {
      try {
        do {
          reloadQueued = false;
          apply(await getBridge().accounts());
        } while (hasQueuedReload());
      } catch (error) {
        useUi.getState().notify(errorMessage(error), 'error');
      } finally {
        reloadInFlight = null;
      }
    })();
    await reloadInFlight;
  };

  const scheduleProgressReload = () => {
    if (reloadTimer !== null) return;
    reloadTimer = setTimeout(() => {
      reloadTimer = null;
      void runReload();
    }, PROGRESS_RELOAD_DEBOUNCE_MS);
  };

  const syncTrayWith = (snapshot: AccountsSnapshot | null) => {
    if (!snapshot) return;
    const updateVersion = useUi.getState().updateState?.update.version;
    void getBridge()
      .updateTray(traySummary(snapshot, Date.now(), updateVersion))
      .catch(() => undefined);
  };

  const apply = (snapshot: AccountsSnapshot) => {
    const previous = get().colors;
    const colors = assignColors(
      previous,
      snapshot.accounts.map((account) => account.email),
    );
    if (JSON.stringify(colors) !== JSON.stringify(previous)) saveColors(colors);
    set({ snapshot, colors });
    syncTrayWith(snapshot);
  };

  const runRefresh = async (force: boolean, bypassCooldown: boolean, email?: string) => {
    const { refresh, snapshot, refreshedAt } = get();
    if (refresh) return;
    if (!force) {
      if (!isWindowActive()) return;
      const nowMs = Date.now();
      const ready = bypassCooldown
        ? snapshot === null || (snapshot.accounts.length > 0 && hasDueAccount(snapshot, nowMs))
        : needsAutoRefresh(snapshot, refreshedAt, nowMs);
      if (!ready) return;
    }
    clearYieldRetry();
    manualRefresh = force;
    yieldedRefresh = false;
    set({
      refresh:
        email === undefined
          ? { position: 0, total: 0 }
          : { position: 0, total: 0, targetEmail: email },
    });
    try {
      await (email === undefined
        ? getBridge().startRefresh(force)
        : getBridge().startRefresh(force, email));
    } catch (error) {
      manualRefresh = false;
      yieldedRefresh = false;
      set({ refresh: null });
      useUi.getState().notify(errorMessage(error), 'error');
    }
  };

  return {
    snapshot: null,
    colors: loadColors(),
    refresh: null,
    refreshedAt: 0,

    load: async () => {
      clearReloadTimer();
      apply(await getBridge().accounts());
    },

    reload: () => {
      clearReloadTimer();
      return runReload();
    },

    refreshQuota: (force = false, email) => runRefresh(force, false, email),

    handleRefresh: (event) => {
      switch (event.event) {
        case 'progress':
          set((state) => ({
            refresh: {
              position: event.position,
              total: event.total,
              ...(state.refresh?.targetEmail ? { targetEmail: state.refresh.targetEmail } : {}),
            },
          }));
          scheduleProgressReload();
          break;
        case 'yielded':
          yieldedRefresh = true;
          clearYieldRetry();
          yieldRetryTimer = setTimeout(() => {
            yieldRetryTimer = null;
            if (isWindowActive()) void runRefresh(false, true);
          }, RETRY_AFTER_YIELD_MS);
          break;
        case 'exit': {
          const wasManual = manualRefresh;
          const wasYielded = yieldedRefresh;
          manualRefresh = false;
          yieldedRefresh = false;
          set(wasYielded ? { refresh: null } : { refresh: null, refreshedAt: Date.now() });
          void get()
            .reload()
            .then(() => {
              if (!wasManual) return;
              const accounts = get().snapshot?.accounts ?? [];
              reportRefreshOutcome(accounts, event.code);
            });
          break;
        }
        case 'done':
          break;
      }
    },

    setRotation: async (email, enabled) => {
      const { snapshot } = get();
      if (!snapshot) return;
      apply({
        ...snapshot,
        accounts: snapshot.accounts.map((account) =>
          account.email === email ? { ...account, in_rotation: enabled } : account,
        ),
      });
      try {
        await getBridge().setRotation(email, enabled);
      } catch (error) {
        useUi.getState().notify(errorMessage(error), 'error');
        await get().reload();
      }
    },

    remove: async (email) => {
      try {
        await getBridge().removeAccount(email);
        await get().reload();
      } catch (error) {
        useUi.getState().notify(errorMessage(error), 'error');
      }
    },

    openCountryPage: async (email) => {
      try {
        await getBridge().openUrl(countryPageUrl(email));
      } catch {
        useUi.getState().notify('没能打开链接', 'error');
      }
    },

    syncTray: () => {
      syncTrayWith(get().snapshot);
    },
  };
});
