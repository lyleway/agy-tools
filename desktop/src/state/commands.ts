/**
 * What the user can ask for, shared by menus, buttons and shortcuts.
 *
 * [INPUT]
 * - bridge::getBridge, MenuAction (POS: 后端桥入口)
 * - domain/session::conversationOf (POS: 会话状态语义)
 * - domain/types::Session (POS: 领域类型)
 * - state/accounts::useAccounts (POS: 账号状态)
 * - state/migration::useMigration (POS: 从 agy-bar 迁移)
 * - state/prefs::saveLaunch, savePendingResume, takePendingResume (POS: 本地偏好)
 * - state/sessions::isAlive, StartOptions, useSessions (POS: 会话状态)
 * - state/ui::errorMessage, SessionPreset, useUi (POS: 界面状态)
 * - state/usage::useUsage (POS: 用量统计)
 * [OUTPUT]
 * - openNewSession / openAccounts / openAbout / openTerminalSettings / openUsage / openMigration /
 *   requestCloseSession / requestQuit / quitNow: 打开对话框、退出应用
 * - startSession / resumeSession / resumePendingSessions: 启动、续接会话（保留代理与自定义会话名），以及启动时自动续聊
 * - downloadUpdate / requestApplyUpdate / applyUpdateNow: 应用内下载并重启更新
 * - handleMenu: 响应菜单
 * [POS] 用户命令。菜单、快捷键与界面按钮触发的动作：新建、续接（带上原会话的代理与自定义名）与关闭会话，打开对话框，
 *       退出确认、自动续聊与版本更新。
 */

import { getBridge } from '../bridge';
import type { MenuAction } from '../bridge';
import { conversationOf } from '../domain/session';
import type { Session } from '../domain/types';
import { useAccounts } from './accounts';
import { useMigration } from './migration';
import { saveLaunch, savePendingResume, takePendingResume } from './prefs';
import { isAlive, useSessions } from './sessions';
import type { StartOptions } from './sessions';
import { useTerminal } from './terminal';
import { errorMessage, useUi } from './ui';
import type { SessionPreset } from './ui';
import { useUsage } from './usage';

export function openNewSession(preset?: SessionPreset): void {
  useUi.getState().open({ kind: 'new-session', preset });
}

/** Opens Account Management; `focus` scrolls to and briefly highlights that account. */
export function openAccounts(focus?: string): void {
  const target = focus?.trim() ?? '';
  useUi
    .getState()
    .open(target === '' ? { kind: 'accounts' } : { kind: 'accounts', focus: target });
}

export function openAbout(): void {
  useUi.getState().open({ kind: 'about' });
}

export function openTerminalSettings(): void {
  void useTerminal.getState().load();
  useUi.getState().open({ kind: 'terminal' });
}

/** Opens the usage panel on the last numbers read while it reads the new ones. */
export function openUsage(): void {
  void useUsage.getState().load();
  useUi.getState().open({ kind: 'usage' });
}

export function openMigration(): void {
  void useMigration.getState().begin();
  useUi.getState().open({ kind: 'migration' });
}

/** A running session asks first; an ended one just goes. */
export function requestCloseSession(id: string): void {
  const session = useSessions.getState().sessions.find((item) => item.id === id);
  if (!session) return;
  if (isAlive(session)) useUi.getState().open({ kind: 'close-session', id });
  else useSessions.getState().close(id);
}

/**
 * Quits, recording the user's session choice when one was made (an empty list included).
 * A failed quit clears that choice; quitting without a new choice leaves an unconsumed one alone.
 */
export async function quitNow(autoResumeIds?: readonly string[]): Promise<void> {
  if (autoResumeIds !== undefined) savePendingResume(autoResumeIds);
  try {
    await getBridge().quit();
  } catch (error) {
    if (autoResumeIds !== undefined) savePendingResume([]);
    useUi.getState().notify(errorMessage(error), 'error');
  }
}

export function requestQuit(): void {
  const ui = useUi.getState();
  if (ui.dialogs.some((dialog) => dialog.kind === 'quit')) return;
  if (useSessions.getState().sessions.some(isAlive)) ui.open({ kind: 'quit' });
  else void quitNow();
}

export async function downloadUpdate(): Promise<void> {
  const ui = useUi.getState();
  const current = ui.updateState;
  if (!current || (current.kind !== 'available' && current.kind !== 'error')) return;
  const { update } = current;
  ui.setUpdateState({ kind: 'downloading', update });
  try {
    await getBridge().prepareUpdate(update);
    useUi.getState().setUpdateState({ kind: 'ready', update });
  } catch (error) {
    useUi.getState().setUpdateState({ kind: 'error', update, message: errorMessage(error) });
  }
}

export async function applyUpdateNow(autoResumeIds?: readonly string[]): Promise<void> {
  const ui = useUi.getState();
  const current = ui.updateState;
  if (!current || current.kind !== 'ready') return;
  const { update } = current;
  if (autoResumeIds !== undefined) savePendingResume(autoResumeIds);
  ui.setUpdateState({ kind: 'restarting', update });
  try {
    await getBridge().applyUpdate();
  } catch (error) {
    if (autoResumeIds !== undefined) savePendingResume([]);
    useUi.getState().setUpdateState({ kind: 'error', update, message: errorMessage(error) });
  }
}

export function requestApplyUpdate(): void {
  const ui = useUi.getState();
  if (ui.updateState?.kind !== 'ready') return;
  if (useSessions.getState().sessions.some(isAlive)) {
    if (!ui.dialogs.some((dialog) => dialog.kind === 'apply-update')) {
      ui.open({ kind: 'apply-update' });
    }
    return;
  }
  void applyUpdateNow();
}

/** Starts a session and remembers the choice for next time. */
export async function startSession(options: StartOptions): Promise<string> {
  try {
    const id = await useSessions.getState().start(options);
    saveLaunch(options);
    return id;
  } catch (error) {
    useUi.getState().notify(errorMessage(error), 'error');
    throw error;
  }
}

/** Reopens a session's conversation, optionally on another account, replacing the session. */
export async function resumeSession(session: Session, account: string): Promise<string> {
  const conversation = conversationOf(session);
  const id = await startSession({
    account,
    model: session.model,
    cwd: session.cwd,
    resume: conversation,
    ...(session.proxy ? { proxy: session.proxy } : {}),
    ...(session.customTitle ? { customTitle: session.customTitle } : {}),
  });
  useSessions.getState().close(session.id);
  return id;
}

/** Continues the sessions selected at the last quit or update restart, once per selection. */
export async function resumePendingSessions(): Promise<void> {
  const ids = takePendingResume();
  if (ids.length === 0) return;
  const selected = new Set(ids);
  const targets = useSessions.getState().sessions.filter(
    (session) =>
      selected.has(session.id) &&
      !isAlive(session) &&
      conversationOf(session) !== '',
  );
  let firstResumed: string | undefined;
  // New tabs are inserted at the top, so resuming from the back keeps the saved tab order.
  for (const session of [...targets].reverse()) {
    try {
      const id = await resumeSession(session, session.account);
      firstResumed = id;
    } catch {
      // startSession already showed the error; keep the ended placeholder for a manual retry.
    }
  }
  if (firstResumed !== undefined) useSessions.getState().activate(firstResumed);
}

export function handleMenu(action: MenuAction): void {
  const sessions = useSessions.getState();
  switch (action) {
    case 'new-session':
      openNewSession();
      break;
    case 'accounts':
      openAccounts();
      break;
    case 'terminal-settings':
      openTerminalSettings();
      break;
    case 'close-session':
      if (sessions.activeId) requestCloseSession(sessions.activeId);
      break;
    case 'previous-session':
      sessions.cycle(-1);
      break;
    case 'next-session':
      sessions.cycle(1);
      break;
    case 'refresh-quota':
      void useAccounts.getState().refreshQuota(true);
      break;
    case 'quit':
      requestQuit();
      break;
  }
}
