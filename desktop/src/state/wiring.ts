/**
 * Connecting the app to its backend: event subscriptions, start-up and the quota timer.
 *
 * [INPUT]
 * - bridge::Bridge, Unsubscribe (POS: 后端桥入口)
 * - domain/quota::AUTO_REFRESH_COOLDOWN_MS (POS: 额度读取与自动选号)
 * - domain/session::reportsQuotaLimit (POS: 会话状态语义)
 * - domain/updateCheck::CURRENT_VERSION, ReleaseUpdate, UPDATE_CHECK_INTERVAL_MS,
 *   UPDATE_FOCUS_COOLDOWN_MS, UPDATE_FAILURE_RETRY_MS (POS: 更新检查的数据与节奏)
 * - state/accounts::isWindowActive, useAccounts (POS: 账号状态)
 * - state/appAuto::useAppAuto (POS: 桌面应用自动换号)
 * - platform/env::isMacOS (POS: 前端平台工具)
 * - state/commands::handleMenu, requestQuit, resumePendingSessions (POS: 用户命令)
 * - state/migration::useMigration (POS: 从 agy-bar 迁移)
 * - state/proxy::useProxy (POS: 网络代理设置)
 * - state/sessions::useSessions (POS: 会话状态)
 * - state/terminal::useTerminal (POS: 终端设置)
 * - state/ui::errorMessage, useUi (POS: 界面状态)
 * [OUTPUT]
 * - connect / boot / checkForUpdate / checkForUpdateNow / startQuotaTimer / startUpdateTimer /
 *   repairHook: 订阅、启动、定时器、修复钩子
 * [POS] 后端接线。连接应用与后端：订阅事件（会话报告额度用尽时立即重读账号额度；额度缓存变化事件节流重读
 *       账号快照）、让桌面应用自动换号的任务跟随所选分组、启动检查与本应用默认代理交给核心、额度定时刷新
 *       （后台发现待预热也立即触发；窗口回到前台重读缓存快照）、更新检查与钩子修复；macOS 上启动后还会接上
 *       失效的终端命令，并看一眼 agy-bar 有没有留下可以迁移的内容。
 */

import type { Bridge, Unsubscribe } from '../bridge';
import { AUTO_REFRESH_COOLDOWN_MS } from '../domain/quota';
import { reportsQuotaLimit } from '../domain/session';
import {
  CURRENT_VERSION,
  UPDATE_CHECK_INTERVAL_MS,
  UPDATE_FAILURE_RETRY_MS,
  UPDATE_FOCUS_COOLDOWN_MS,
} from '../domain/updateCheck';
import type { ReleaseUpdate } from '../domain/updateCheck';
import { isMacOS } from '../platform/env';
import { isWindowActive, useAccounts } from './accounts';
import { useAppAuto } from './appAuto';
import { handleMenu, requestQuit, resumePendingSessions } from './commands';
import { useMigration } from './migration';
import { useProxy } from './proxy';
import { useSessions } from './sessions';
import { useTerminal } from './terminal';
import { errorMessage, useUi } from './ui';

export function connect(bridge: Bridge): Unsubscribe {
  let quotaReloadTimer: ReturnType<typeof setTimeout> | null = null;
  const reloadAccountsSoon = () => {
    if (!isWindowActive() || quotaReloadTimer !== null) return;
    quotaReloadTimer = setTimeout(() => {
      quotaReloadTimer = null;
      if (isWindowActive()) void useAccounts.getState().reload();
    }, 250);
  };
  const subscriptions = [
    bridge.onRefresh((event) => {
      useAccounts.getState().handleRefresh(event);
    }),
    bridge.onQuotaChanged(reloadAccountsSoon),
    bridge.onSessionStatus((id, status) => {
      const before = useSessions.getState().sessions.find((session) => session.id === id)?.status;
      useSessions.getState().applyStatus(id, status);
      // A session writes the quota it ran out of into the cache before it says so: show it now,
      // not at the next refresh.
      if (reportsQuotaLimit(status, before ?? null)) void useAccounts.getState().reload();
    }),
    bridge.onSessionExit((id, code) => {
      useSessions.getState().applyExit(id, code);
    }),
    bridge.onAppAuto((event) => {
      useAppAuto.getState().handleEvent(event);
    }),
    bridge.onMenu(handleMenu),
    bridge.onCloseRequested(requestQuit),
    // The task that switches the Antigravity app's account runs while a group is chosen, from
    // the first read of the accounts on.
    useAccounts.subscribe((state, previous) => {
      if (state.snapshot?.app_auto_group !== previous.snapshot?.app_auto_group) {
        useAppAuto.getState().sync();
      }
    }),
  ];
  return () => {
    if (quotaReloadTimer !== null) {
      clearTimeout(quotaReloadTimer);
      quotaReloadTimer = null;
    }
    subscriptions.forEach((unsubscribe) => {
      unsubscribe();
    });
  };
}

export async function boot(bridge: Bridge): Promise<void> {
  const ui = useUi.getState();
  ui.setBoot({ phase: 'loading' });
  try {
    const health = await bridge.health();
    if (!health.agy_installed) {
      ui.setBoot({
        phase: 'blocked',
        title: '没有找到 Antigravity',
        detail:
          '请先安装 Antigravity 命令行工具（agy），再重新打开本应用。' +
          `已查找：${health.agy_path}，以及 PATH 中的 agy。`,
      });
      return;
    }
    ui.setHookProblem(await hookProblemAfterRepair(bridge, health.hook_problem !== null));
    ui.setHome(await bridge.defaultDirectory());
    await useProxy.getState().adoptLegacy();
    await useAccounts.getState().load();
    await useSessions.getState().restoreSaved();
    await useSessions.getState().refreshModels((id) => bridge.conversationModel(id));
    await resumePendingSessions();
    ui.setBoot({ phase: 'ready' });
    void useAccounts.getState().refreshQuota(false);
    if (isMacOS()) {
      // One after the other: the second look should see what the first one left.
      void useTerminal
        .getState()
        .mend()
        .then(() => useMigration.getState().check());
    }
    if (!import.meta.env.VITEST) {
      void checkForUpdate(bridge);
    }
  } catch (error) {
    ui.setBoot({ phase: 'blocked', title: '无法启动', detail: errorMessage(error) });
  }
}

/** Puts a found release on screen unless it was dismissed (a manual check passes force). */
function presentUpdate(update: ReleaseUpdate, force: boolean): void {
  const ui = useUi.getState();
  if (!force && ui.dismissedUpdateVersion === update.version) return;
  if (ui.updateState && ui.updateState.update.version === update.version) return;
  if (
    ui.updateState &&
    (ui.updateState.kind === 'downloading' ||
      ui.updateState.kind === 'ready' ||
      ui.updateState.kind === 'restarting')
  ) {
    return;
  }
  ui.setUpdateState({ kind: 'available', update });
  useAccounts.getState().syncTray();
}

/** Whether the backend answered; a failure returns false so callers can retry sooner. */
export async function checkForUpdate(bridge: Bridge): Promise<boolean> {
  try {
    const update = await bridge.checkUpdate();
    if (update) presentUpdate(update, false);
    return true;
  } catch {
    // Update checks are strictly non-blocking and silent on transient network failures.
    return false;
  }
}

/** The manual check from About: says the outcome out loud instead of failing silently. */
export async function checkForUpdateNow(bridge: Bridge): Promise<void> {
  const ui = useUi.getState();
  try {
    const update = await bridge.checkUpdate();
    if (!update) {
      ui.notify(`已是最新版本 v${CURRENT_VERSION}`, 'success');
      return;
    }
    presentUpdate(update, true);
  } catch (error) {
    ui.notify(errorMessage(error), 'error');
  }
}

/**
 * Periodically checks for new releases and re-checks when returning after the cooldown.
 * A failed check earns a short retry cooldown instead of the full one, so a transient
 * failure (say a rate-limited request) does not hide a release for half an hour.
 */
export function startUpdateTimer(bridge: Bridge): Unsubscribe {
  // The boot check's outcome is unknown here, so the first focus retry comes soon;
  // any answered check then stretches the cooldown to the full interval.
  let lastAttemptAt = Date.now();
  let cooldownMs = UPDATE_FAILURE_RETRY_MS;
  const attempt = () => {
    lastAttemptAt = Date.now();
    void checkForUpdate(bridge).then((answered) => {
      cooldownMs = answered ? UPDATE_FOCUS_COOLDOWN_MS : UPDATE_FAILURE_RETRY_MS;
    });
  };
  const checkIfDue = () => {
    if (useUi.getState().boot.phase !== 'ready' || !isWindowActive()) return;
    if (Date.now() - lastAttemptAt < cooldownMs) return;
    attempt();
  };
  const onVisibilityChange = () => {
    if (!document.hidden) checkIfDue();
  };
  const timer = setInterval(() => {
    if (useUi.getState().boot.phase !== 'ready') return;
    attempt();
  }, UPDATE_CHECK_INTERVAL_MS);
  window.addEventListener('focus', checkIfDue);
  document.addEventListener('visibilitychange', onVisibilityChange);
  return () => {
    clearInterval(timer);
    window.removeEventListener('focus', checkIfDue);
    document.removeEventListener('visibilitychange', onVisibilityChange);
  };
}

/** Keeps quota fresh while the app window is visible and focused. */
export function startQuotaTimer(): Unsubscribe {
  const refreshIfReady = () => {
    if (useUi.getState().boot.phase !== 'ready') return;
    // `refreshQuota` still waits for an active window before a normal automatic refresh, but a
    // pending weekly warmup triggers at once even when the window is in the background.
    void useAccounts.getState().refreshQuota(false);
  };
  const onForeground = () => {
    if (useUi.getState().boot.phase !== 'ready') return;
    // Re-read the cached snapshot even when no probe is due, so live quota changes show now.
    void useAccounts.getState().reload();
    refreshIfReady();
  };
  const onVisibilityChange = () => {
    if (!document.hidden) onForeground();
  };
  const timer = setInterval(refreshIfReady, AUTO_REFRESH_COOLDOWN_MS);
  window.addEventListener('focus', onForeground);
  document.addEventListener('visibilitychange', onVisibilityChange);
  return () => {
    clearInterval(timer);
    window.removeEventListener('focus', onForeground);
    document.removeEventListener('visibilitychange', onVisibilityChange);
  };
}

/**
 * The hook is a prerequisite for automatic rotation, not a preference: repair it silently
 * while the loading screen is up, and leave the banner only for repairs that did not take.
 */
async function hookProblemAfterRepair(bridge: Bridge, problem: boolean): Promise<boolean> {
  if (!problem) return false;
  try {
    await bridge.installHook();
    return (await bridge.health()).hook_problem !== null;
  } catch {
    return true;
  }
}

/** Repairs the hook that lets sessions report quota exhaustion, then verifies it took. */
export async function repairHook(bridge: Bridge): Promise<void> {
  const ui = useUi.getState();
  try {
    await bridge.installHook();
    const healthy = (await bridge.health()).hook_problem === null;
    ui.setHookProblem(!healthy);
    if (healthy) {
      ui.notify('已启用额度用尽提醒', 'success');
    } else {
      ui.notify('自动轮换仍未启用，请检查 agy 设置后重试', 'error');
    }
  } catch (error) {
    ui.notify(errorMessage(error), 'error');
  }
}
