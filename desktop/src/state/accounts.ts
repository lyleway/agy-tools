/**
 * [INPUT]
 * - bridge::AppSwitchStatus, getBridge, RefreshEvent (POS: 后端桥入口)
 * - domain/format::localPart (POS: 文案格式化)
 * - domain/palette::assignColors, ColorAssignments (POS: 账号配色)
 * - domain/quota::hasDueAccount, healthOf, needsAutoRefresh, staleReason (POS: 额度读取与自动选号)
 * - domain/warmup::warmupNeedsRefresh (POS: 每周额度预热状态)
 * - domain/region::countryPageUrl (POS: 账号地区)
 * - domain/tray::traySummary (POS: 状态栏摘要)
 * - domain/types::Account, AccountSubscription, AccountsSnapshot (POS: 领域类型)
 * - state/prefs::loadColors, saveColors (POS: 本地偏好)
 * - state/ui::errorMessage, useUi (POS: 界面状态)
 * [OUTPUT]
 * - useAccounts: 账号状态仓库
 * - accountOf: 按邮箱取账号
 * - isWindowActive: 当前窗口是否处于前台可见且聚焦状态
 * [POS] 账号状态。账号快照、账号颜色与额度刷新进度（单个账号的刷新记着是哪一个，结束时的提示只说它）；
 *       发现待预热或周限刚到期时立即刷新、收到预热开始事件时重读账号快照；
 *       刷新、立即核对某个账号、设置轮换分组、权重、别名与订阅档案、移除账号、让 Antigravity 桌面应用改用某个账号都经桥完成。
 */

import { create } from 'zustand';
import { getBridge } from '../bridge';
import type { AppSwitchStatus, RefreshEvent } from '../bridge';
import { localPart } from '../domain/format';
import { assignColors } from '../domain/palette';
import type { ColorAssignments } from '../domain/palette';
import { hasDueAccount, healthOf, needsAutoRefresh, staleReason } from '../domain/quota';
import { countryPageUrl } from '../domain/region';
import { traySummary } from '../domain/tray';
import { warmupNeedsRefresh } from '../domain/warmup';
import type { Account, AccountSubscription, AccountsSnapshot } from '../domain/types';
import { loadColors, saveColors } from './prefs';
import { errorMessage, useUi } from './ui';

/** A refresh that gave way to a session starting is tried again after this long. */
const RETRY_AFTER_YIELD_MS = 20_000;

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
  /** The account the Antigravity app is being switched to, while that is under way. */
  appSwitching: string | null;
  load: () => Promise<void>;
  reload: () => Promise<void>;
  refreshQuota: (force?: boolean, email?: string) => Promise<void>;
  /**
   * Checks one account right now, because its login just changed. A refresh already running may
   * have read the old login, so the check starts when that one ends instead of being dropped.
   */
  verifyAccount: (email: string) => Promise<void>;
  handleRefresh: (event: RefreshEvent) => void;
  /**
   * Puts the account in a rotation group; an empty name takes it out of its group. Resolves
   * with whether it was saved; a refusal is already shown to the user.
   */
  setRotationGroup: (email: string, group: string) => Promise<boolean>;
  /** Weighs the account; resolves with whether it was saved (a refusal is already shown). */
  setWeight: (email: string, weight: number) => Promise<boolean>;
  /** Gives the account an alias, or takes it away when empty; resolves like `setWeight`. */
  setAlias: (email: string, alias: string) => Promise<boolean>;
  /** Saves the account's local subscription details, or removes them when all are empty. */
  setSubscription: (email: string, subscription: AccountSubscription) => Promise<boolean>;
  remove: (email: string) => Promise<void>;
  /**
   * Makes the Antigravity app use the account. A running app has to be quit and reopened, which
   * interrupts its work, so unless `quitRunning` says the user agreed, the confirmation opens.
   */
  switchApp: (email: string, quitRunning?: boolean) => Promise<void>;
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

function appSwitchNote(status: Exclude<AppSwitchStatus, 'needs_quit'>, email: string): string {
  const name = localPart(email);
  switch (status) {
    case 'switched':
      return `已让 Antigravity 使用 ${name}，下次打开时生效`;
    case 'reopened':
      return `Antigravity 已重新打开，现在使用 ${name}`;
    case 'live':
      return `Antigravity 已换成 ${name}，无需重启`;
    case 'unchanged':
      return `Antigravity 已经在使用 ${name}`;
  }
}

/**
 * Tells the user how a manual refresh ended. A refresh asked for one account speaks of that account
 * alone: the others were not asked, so how they stand is not its outcome.
 */
function reportRefreshOutcome(
  accounts: readonly Account[],
  exitCode: number | null,
  targetEmail?: string,
): void {
  const ui = useUi.getState();
  const covered =
    targetEmail === undefined ? accounts : accounts.filter((account) => account.email === targetEmail);
  const relogin = covered.filter(
    (account) => healthOf(account) === 'login' || staleReason(account.quota)?.suggestRelogin === true,
  );
  if (relogin.length > 0) {
    const names = relogin.map((account) => localPart(account.email)).join('、');
    ui.notify(`账号登录已失效（${names}），请到账号管理重新登录`, 'error');
    return;
  }
  const failed = covered.filter(
    (account) => healthOf(account) === 'unreachable' || staleReason(account.quota) !== null,
  );
  if (failed.length > 0) {
    const names = failed.map((account) => localPart(account.email)).join('、');
    ui.notify(
      targetEmail === undefined
        ? `部分账号额度刷新失败（${names}），请检查网络或代理`
        : `${names} 的额度刷新失败，请检查网络或代理`,
      'error',
    );
    return;
  }
  if (exitCode !== null && exitCode !== 0) {
    ui.notify('刷新额度没有成功，请检查网络后重试', 'error');
    return;
  }
  if (targetEmail === undefined) {
    ui.notify('已刷新全部账号额度', 'success');
  } else if (covered.length > 0) {
    // An account removed while it was refreshed has nothing left to report.
    ui.notify(`已刷新 ${localPart(targetEmail)} 的额度`, 'success');
  }
}

export const useAccounts = create<AccountsState>()((set, get) => {
  let manualRefresh = false;
  let yieldedRefresh = false;
  let yieldRetryTimer: ReturnType<typeof setTimeout> | null = null;
  /** Accounts to check once the running refresh ends, one refresh each, in the order asked. */
  const pendingVerifications: string[] = [];

  const clearYieldRetry = () => {
    if (yieldRetryTimer !== null) {
      clearTimeout(yieldRetryTimer);
      yieldRetryTimer = null;
    }
  };

  let reloadInFlight: Promise<void> | null = null;
  let reloadRequests = 0;

  /**
   * Reads the accounts one read at a time. Requests that arrive during a read share one more read
   * afterwards, so answers cannot finish out of order and a burst costs two reads at most.
   */
  const reloadOneAtATime = (): Promise<void> => {
    reloadRequests += 1;
    if (reloadInFlight !== null) return reloadInFlight;
    reloadInFlight = (async () => {
      try {
        let served: number;
        do {
          served = reloadRequests;
          try {
            apply(await getBridge().accounts());
          } catch (error) {
            useUi.getState().notify(errorMessage(error), 'error');
          }
        } while (served !== reloadRequests);
      } finally {
        reloadInFlight = null;
      }
    })();
    return reloadInFlight;
  };

  const syncTrayWith = (snapshot: AccountsSnapshot | null) => {
    if (!snapshot) return;
    const updateVersion = useUi.getState().updateState?.update.version;
    void getBridge()
      .updateTray(traySummary(snapshot, Date.now(), updateVersion, useUi.getState().accountSort))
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

  /**
   * Edits one account through the core and shows what the core answers: it owns the spelling, so
   * what it kept is what the account shows. A refusal is told to the user.
   */
  const edit = async (email: string, ask: () => Promise<Partial<Account>>): Promise<boolean> => {
    try {
      const kept = await ask();
      const { snapshot } = get();
      if (snapshot) {
        apply({
          ...snapshot,
          accounts: snapshot.accounts.map((account) =>
            account.email === email ? { ...account, ...kept } : account,
          ),
        });
      }
      return true;
    } catch (error) {
      useUi.getState().notify(errorMessage(error), 'error');
      return false;
    }
  };

  const runRefresh = async (force: boolean, bypassCooldown: boolean, email?: string) => {
    const { refresh, snapshot, refreshedAt } = get();
    if (refresh) return;
    if (!force) {
      const nowMs = Date.now();
      const warmupDue = warmupNeedsRefresh(snapshot, nowMs);
      if (!warmupDue && !isWindowActive()) return;
      const ready = bypassCooldown
        ? snapshot === null ||
          (snapshot.accounts.length > 0 && (hasDueAccount(snapshot, nowMs) || warmupDue))
        : warmupDue || needsAutoRefresh(snapshot, refreshedAt, nowMs);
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
      // A core that cannot start would fail the queued checks the same way.
      pendingVerifications.length = 0;
      set({ refresh: null });
      useUi.getState().notify(errorMessage(error), 'error');
    }
  };

  return {
    snapshot: null,
    colors: loadColors(),
    refresh: null,
    refreshedAt: 0,
    appSwitching: null,

    load: async () => {
      apply(await getBridge().accounts());
    },

    reload: reloadOneAtATime,

    refreshQuota: (force = false, email) => runRefresh(force, false, email),

    verifyAccount: async (email) => {
      if (get().refresh === null) {
        await runRefresh(true, false, email);
      } else if (!pendingVerifications.includes(email)) {
        pendingVerifications.push(email);
      }
    },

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
          void get().reload();
          break;
        case 'warmup':
          void get().reload();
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
          // Read before the next queued check replaces the progress: the outcome is of this refresh.
          const targetEmail = get().refresh?.targetEmail;
          manualRefresh = false;
          yieldedRefresh = false;
          set(wasYielded ? { refresh: null } : { refresh: null, refreshedAt: Date.now() });
          const verifyNext = pendingVerifications.shift();
          if (verifyNext !== undefined) void runRefresh(true, false, verifyNext);
          void get()
            .reload()
            .then(() => {
              if (!wasManual) return;
              const accounts = get().snapshot?.accounts ?? [];
              reportRefreshOutcome(accounts, event.code, targetEmail);
            });
          break;
        }
        case 'done':
          break;
      }
    },

    setRotationGroup: (email, group) =>
      edit(email, async () => ({ rotation_group: await getBridge().setRotationGroup(email, group) })),

    setWeight: (email, weight) =>
      edit(email, async () => ({ weight: await getBridge().setWeight(email, weight) })),

    setAlias: (email, alias) =>
      edit(email, async () => ({ alias: await getBridge().setAlias(email, alias) })),

    setSubscription: (email, subscription) =>
      edit(email, async () => {
        const kept = await getBridge().setSubscription(email, subscription);
        return kept === null ? { subscription: undefined } : { subscription: kept };
      }),

    remove: async (email) => {
      try {
        await getBridge().removeAccount(email);
        await get().reload();
      } catch (error) {
        useUi.getState().notify(errorMessage(error), 'error');
      }
    },

    switchApp: async (email, quitRunning = false) => {
      if (get().appSwitching !== null) return;
      set({ appSwitching: email });
      // Nothing changed when the app is waiting for the user's agreement; after a failure the
      // login may already have been replaced, so only that one case skips the re-read.
      let waitingForAgreement = false;
      try {
        const status = await getBridge().switchApp(email, quitRunning);
        if (status === 'needs_quit') {
          waitingForAgreement = true;
          useUi.getState().open({ kind: 'switch-app', email });
        } else {
          useUi.getState().notify(appSwitchNote(status, email), 'success');
        }
      } catch (error) {
        useUi.getState().notify(errorMessage(error), 'error');
      }
      if (!waitingForAgreement) await get().reload();
      set({ appSwitching: null });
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
