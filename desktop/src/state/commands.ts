/**
 * What the user can ask for, shared by menus, buttons and shortcuts.
 *
 * [INPUT]
 * - bridge::getBridge, MenuAction (POS: 后端桥入口)
 * - domain/proxy::parseProxyInput (POS: 网络代理规则)
 * - domain/types::Session (POS: 领域类型)
 * - domain/updateCheck::ReleaseUpdate (POS: 更新检查的数据与节奏)
 * - state/accounts::useAccounts (POS: 账号状态)
 * - state/appAuto::useAppAuto (POS: 桌面应用自动换号)
 * - state/migration::useMigration (POS: 从 agy-bar 迁移)
 * - state/prefs::saveDefaultProxy, saveLaunch (POS: 本地偏好)
 * - state/sessions::isAlive, StartOptions, useSessions (POS: 会话状态)
 * - state/ui::errorMessage, SessionPreset, useUi (POS: 界面状态)
 * [OUTPUT]
 * - openNewSession / openAccounts / openAbout / openTerminalSettings / openMigration /
 *   requestCloseSession / requestQuit: 打开对话框
 * - startSession / resumeSession / applyDefaultProxy: 启动、续接会话与保存默认代理（后台任务随之换用新代理）
 * - showReleaseNotes / downloadUpdate / requestApplyUpdate / applyUpdateNow: 查看更新内容、应用内下载并重启更新
 * - handleMenu: 响应菜单
 * [POS] 用户命令。菜单、快捷键与界面按钮触发的动作：新建、续接与关闭会话，打开对话框，退出确认与版本更新。
 */

import { getBridge } from '../bridge';
import type { MenuAction } from '../bridge';
import { parseProxyInput } from '../domain/proxy';
import type { Session } from '../domain/types';
import type { ReleaseUpdate } from '../domain/updateCheck';
import { useAccounts } from './accounts';
import { useAppAuto } from './appAuto';
import { useMigration } from './migration';
import { saveDefaultProxy, saveLaunch } from './prefs';
import { isAlive, useSessions } from './sessions';
import type { StartOptions } from './sessions';
import { useTerminal } from './terminal';
import { errorMessage, useUi } from './ui';
import type { SessionPreset } from './ui';

export function openNewSession(preset?: SessionPreset): void {
  useUi.getState().open({ kind: 'new-session', preset });
}

export function openAccounts(): void {
  useUi.getState().open({ kind: 'accounts' });
}

export function openAbout(): void {
  useUi.getState().open({ kind: 'about' });
}

export function openTerminalSettings(): void {
  void useTerminal.getState().load();
  useUi.getState().open({ kind: 'terminal' });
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

export function requestQuit(): void {
  const ui = useUi.getState();
  if (ui.dialogs.some((dialog) => dialog.kind === 'quit')) return;
  if (useSessions.getState().sessions.some(isAlive)) ui.open({ kind: 'quit' });
  else void getBridge().quit();
}

/** The notes open in the app; a release published without any can only be read on its page. */
export function showReleaseNotes(update: ReleaseUpdate): void {
  if (update.notes) useUi.getState().open({ kind: 'release-notes', update });
  else void getBridge().openUrl(update.url);
}

export async function downloadUpdate(): Promise<void> {
  const ui = useUi.getState();
  const current = ui.updateState;
  if (!current || (current.kind !== 'available' && current.kind !== 'error')) return;
  const { update } = current;
  if (!update.download_url) {
    await getBridge().openUrl(update.url);
    return;
  }
  ui.setUpdateState({ kind: 'downloading', update });
  try {
    await getBridge().prepareUpdate(update);
    useUi.getState().setUpdateState({ kind: 'ready', update });
  } catch (error) {
    useUi.getState().setUpdateState({ kind: 'error', update, message: errorMessage(error) });
  }
}

export async function applyUpdateNow(): Promise<void> {
  const ui = useUi.getState();
  const current = ui.updateState;
  if (!current || current.kind !== 'ready') return;
  const { update } = current;
  ui.setUpdateState({ kind: 'restarting', update });
  try {
    await getBridge().applyUpdate();
  } catch (error) {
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

/** Validates, syncs to the backend, and remembers the default proxy for non-session tasks. */
export async function applyDefaultProxy(rawProxy: string): Promise<string> {
  const parsed = parseProxyInput(rawProxy);
  if (!parsed.ok) throw new Error(parsed.error);
  const applied = await getBridge().setDefaultProxy(parsed.value);
  saveDefaultProxy(applied);
  useUi.getState().setDefaultProxy(applied);
  // A task already running keeps the proxy it started with.
  useAppAuto.getState().restart();
  return applied;
}

/** Starts a session and remembers the choice for next time. */
export async function startSession(options: StartOptions): Promise<void> {
  try {
    await useSessions.getState().start(options);
    saveLaunch({ ...options, proxy: options.proxy ?? '' });
  } catch (error) {
    useUi.getState().notify(errorMessage(error), 'error');
    throw error;
  }
}

/** Reopens a session's conversation, optionally on another account, replacing the session. */
export async function resumeSession(session: Session, account: string): Promise<void> {
  const conversation = session.status?.conversation_id ?? '';
  await startSession({
    account,
    model: session.model,
    cwd: session.cwd,
    resume: conversation,
    ...(session.proxy ? { proxy: session.proxy } : {}),
  });
  useSessions.getState().close(session.id);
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
    case 'open-update': {
      const update = useUi.getState().updateState?.update;
      if (update) void getBridge().openUrl(update.url);
      break;
    }
    case 'quit':
      requestQuit();
      break;
  }
}
