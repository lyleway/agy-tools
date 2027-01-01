/**
 * [INPUT]
 * - bridge/types::AddAccountEvent, AppAutoEvent, AppSwitchStatus, Bridge, ClipboardContent, MenuAction, RefreshEvent, Unsubscribe (POS: 后端桥接口)
 * - domain/migration::MigrationPlan, MigrationUndone (POS: 从 agy-bar 迁移)
 * - domain/proxy::ProxyMode, ProxyStatus (POS: 网络代理规则)
 * - domain/terminal::CompactionMode, DisplayItem, DisplaySettings, TerminalStatus (POS: 终端命令与设置语义)
 * - domain/types::AccountsSnapshot, Health, RecentConversation, SessionRequest, SessionStatus (POS: 领域类型)
 * - domain/updateCheck::AgyCliVersion, ReleaseUpdate (POS: 更新检查的数据与节奏)
 * - domain/usage::UsageReports (POS: 用量报告的数据)
 * [OUTPUT]
 * - tauriBridge: 真实后端桥
 * [POS] Tauri 后端桥。把桥接口映射到 Tauri 的命令与事件（含系统剪贴板读写），失败统一成用户能读懂的句子。
 */

import { Channel, invoke } from '@tauri-apps/api/core';
import { listen } from '@tauri-apps/api/event';
import { open } from '@tauri-apps/plugin-dialog';
import { openUrl } from '@tauri-apps/plugin-opener';
import type { MigrationPlan, MigrationUndone } from '../domain/migration';
import type { ProxyMode, ProxyStatus } from '../domain/proxy';
import type {
  CompactionMode,
  DisplayItem,
  DisplaySettings,
  TerminalStatus,
} from '../domain/terminal';
import type {
  AccountSubscription,
  AccountsSnapshot,
  Health,
  RecentConversation,
  SessionRequest,
  SessionStatus,
} from '../domain/types';
import type { AgyCliVersion, ReleaseUpdate } from '../domain/updateCheck';
import type { UsageReports } from '../domain/usage';
import type {
  AddAccountEvent,
  AppAutoEvent,
  AppSwitchStatus,
  Bridge,
  ClipboardContent,
  MenuAction,
  RefreshEvent,
  SessionAttachment,
  TraySummary,
  Unsubscribe,
} from './types';

const GENERIC_FAILURE = '操作没有成功，请再试一次';

/** Every backend command with the arguments it takes and the answer it gives. */
interface Commands {
  health: { args: undefined; result: Health };
  agy_version: { args: undefined; result: AgyCliVersion };
  install_hook: { args: undefined; result: undefined };
  accounts: { args: undefined; result: AccountsSnapshot };
  conversations: { args: undefined; result: { conversations: RecentConversation[] } };
  conversation_model: { args: { id: string }; result: { model: string } };
  usage_report: { args: undefined; result: UsageReports };
  set_rotation_group: {
    args: { email: string; group: string };
    result: { group: string | null };
  };
  set_weight: { args: { email: string; weight: number }; result: { weight: number } };
  set_alias: { args: { email: string; alias: string }; result: { alias: string } };
  set_subscription: {
    args: {
      email: string;
      plan: string;
      price: string;
      period: string;
      nextPayment: string;
      paymentCard: string;
    };
    result: { subscription: AccountSubscription | null };
  };
  remove_account: { args: { email: string }; result: undefined };
  switch_app: {
    args: { email: string; quitRunning: boolean };
    result: { status: AppSwitchStatus };
  };
  set_app_auto_group: { args: { group: string }; result: { group: string | null } };
  terminal_status: { args: undefined; result: TerminalStatus };
  terminal_install: { args: undefined; result: TerminalStatus };
  terminal_uninstall: { args: undefined; result: TerminalStatus };
  display_settings: { args: undefined; result: DisplaySettings };
  set_display: { args: { item: DisplayItem; enabled: boolean }; result: { enabled: boolean } };
  compaction_settings: { args: undefined; result: { mode: CompactionMode } };
  set_compaction: { args: { mode: CompactionMode }; result: { mode: CompactionMode } };
  migration_preview: { args: { accountsOnly: boolean }; result: MigrationPlan };
  migration_apply: { args: { accountsOnly: boolean }; result: MigrationPlan };
  migration_rollback: { args: undefined; result: MigrationUndone };
  default_directory: { args: undefined; result: string };
  clipboard_read: { args: undefined; result: ClipboardContent };
  clipboard_write: { args: { text: string }; result: undefined };
  proxy_status: { args: undefined; result: ProxyStatus };
  proxy_set: { args: { mode: ProxyMode; url: string }; result: ProxyStatus };
  proxy_bypass: { args: { hosts: string[] }; result: ProxyStatus };
  start_refresh: { args: { force: boolean; email: string | null }; result: undefined };
  start_add_account: { args: undefined; result: undefined };
  submit_auth_code: { args: { code: string }; result: undefined };
  cancel_add_account: { args: undefined; result: undefined };
  start_app_auto: { args: undefined; result: undefined };
  stop_app_auto: { args: undefined; result: undefined };
  create_session: {
    args: { request: SessionRequest; onData: Channel<ArrayBuffer | number[]> };
    result: string;
  };
  live_session_ids: { args: undefined; result: string[] };
  attach_session: {
    args: { id: string; onData: Channel<ArrayBuffer | number[]> };
    result: SessionAttachment | null;
  };
  swap_session: { args: { id: string; account: string }; result: undefined };
  write_session: { args: { id: string; data: string }; result: undefined };
  resize_session: { args: { id: string; cols: number; rows: number }; result: undefined };
  close_session: { args: { id: string }; result: undefined };
  delete_session: {
    args: { sessionId: string; conversationId: string };
    result: undefined;
  };
  running_sessions: { args: undefined; result: number };
  quit_app: { args: undefined; result: undefined };
  request_quit: { args: undefined; result: undefined };
  show_main: { args: undefined; result: undefined };
  update_tray: { args: { summary: TraySummary }; result: undefined };
  check_update: { args: undefined; result: ReleaseUpdate | null };
  prepare_update: { args: { info: ReleaseUpdate }; result: string };
  apply_update: { args: undefined; result: undefined };
}

type CallArgs<K extends keyof Commands> = Commands[K]['args'] extends undefined
  ? []
  : [args: Commands[K]['args']];

/** Backend failures are already sentences for the user. */
async function call<K extends keyof Commands>(
  command: K,
  ...args: CallArgs<K>
): Promise<Commands[K]['result']> {
  try {
    return await invoke<Commands[K]['result']>(command, args[0]);
  } catch (error) {
    const message = typeof error === 'string' && error !== '' ? error : GENERIC_FAILURE;
    throw new Error(message, { cause: error });
  }
}

/** Input, resizes and closes of a session that has just ended are not worth reporting. */
function ignore(): void {
  // Nothing to do: the session is already gone.
}

/** Every event the backend emits, with its payload. */
interface Events {
  refresh: RefreshEvent;
  'add-account': AddAccountEvent;
  'app-auto': AppAutoEvent;
  'session-status': { id: string; status: SessionStatus };
  'session-exit': { id: string; code: number | null };
  'quota-changed': null;
  menu: MenuAction;
  'close-requested': null;
  'tray-sync': null;
}

function subscribe<K extends keyof Events>(
  name: K,
  handler: (payload: Events[K]) => void,
): Unsubscribe {
  const ready = listen<Events[K]>(name, (event) => {
    handler(event.payload);
  });
  return () => {
    void ready.then((unlisten) => {
      unlisten();
    });
  };
}

function toBytes(message: ArrayBuffer | number[]): Uint8Array {
  return message instanceof ArrayBuffer ? new Uint8Array(message) : Uint8Array.from(message);
}

export const tauriBridge: Bridge = {
  health: () => call('health'),
  agyVersion: () => call('agy_version'),
  installHook: () => call('install_hook'),
  accounts: () => call('accounts'),
  conversations: async () => (await call('conversations')).conversations,
  conversationModel: async (id) => (await call('conversation_model', { id })).model,
  usage: () => call('usage_report'),
  setRotationGroup: async (email, group) =>
    (await call('set_rotation_group', { email, group })).group,
  setWeight: async (email, weight) => (await call('set_weight', { email, weight })).weight,
  setAlias: async (email, alias) => (await call('set_alias', { email, alias })).alias,
  setSubscription: async (email, subscription) =>
    (
      await call('set_subscription', {
        email,
        plan: subscription.plan,
        price: subscription.price,
        period: subscription.period,
        nextPayment: subscription.next_payment,
        paymentCard: subscription.payment_card,
      })
    ).subscription,
  removeAccount: (email) => call('remove_account', { email }),
  switchApp: async (email, quitRunning) =>
    (await call('switch_app', { email, quitRunning })).status,
  setAppAutoGroup: async (group) => (await call('set_app_auto_group', { group })).group,
  startAppAuto: () => call('start_app_auto'),
  stopAppAuto: () => call('stop_app_auto'),
  terminalStatus: () => call('terminal_status'),
  terminalInstall: () => call('terminal_install'),
  terminalUninstall: () => call('terminal_uninstall'),
  displaySettings: () => call('display_settings'),
  setDisplay: async (item, enabled) => (await call('set_display', { item, enabled })).enabled,
  compactionSettings: async () => (await call('compaction_settings')).mode,
  setCompaction: async (mode) => (await call('set_compaction', { mode })).mode,
  migrationPreview: (accountsOnly) => call('migration_preview', { accountsOnly }),
  migrationApply: (accountsOnly) => call('migration_apply', { accountsOnly }),
  migrationRollback: () => call('migration_rollback'),
  defaultDirectory: () => call('default_directory'),
  pickDirectory: async (start) => {
    const chosen = await open({ directory: true, multiple: false, defaultPath: start });
    return typeof chosen === 'string' ? chosen : null;
  },
  openUrl: (url) => openUrl(url),
  clipboardRead: () => call('clipboard_read'),
  clipboardWrite: (text) => call('clipboard_write', { text }),
  proxyStatus: () => call('proxy_status'),
  proxySet: (mode, url) => call('proxy_set', { mode, url }),
  proxyBypass: (hosts) => call('proxy_bypass', { hosts }),

  startRefresh: (force, email) => call('start_refresh', { force, email: email ?? null }),
  startAddAccount: () => call('start_add_account'),
  submitAuthCode: (code) => call('submit_auth_code', { code }),
  cancelAddAccount: () => call('cancel_add_account'),

  createSession: (request, onOutput) => {
    const channel = new Channel<ArrayBuffer | number[]>();
    channel.onmessage = (message) => {
      onOutput(toBytes(message));
    };
    return call('create_session', { request, onData: channel });
  },
  liveSessionIds: () => call('live_session_ids'),
  attachSession: (id, onOutput) => {
    const channel = new Channel<ArrayBuffer | number[]>();
    channel.onmessage = (message) => {
      onOutput(toBytes(message));
    };
    return call('attach_session', { id, onData: channel });
  },
  swapSession: (id, account) => call('swap_session', { id, account }),
  writeSession: (id, data) => {
    void call('write_session', { id, data }).catch(ignore);
  },
  resizeSession: (id, cols, rows) => {
    void call('resize_session', { id, cols, rows }).catch(ignore);
  },
  closeSession: (id) => {
    void call('close_session', { id }).catch(ignore);
  },
  deleteSession: (sessionId, conversationId) =>
    call('delete_session', { sessionId, conversationId }),
  runningSessions: () => call('running_sessions'),
  quit: () => call('quit_app'),
  requestQuit: () => call('request_quit'),
  showMain: () => call('show_main'),
  updateTray: (summary) => call('update_tray', { summary }),
  checkUpdate: () => call('check_update'),
  prepareUpdate: (info) => call('prepare_update', { info }),
  applyUpdate: () => call('apply_update'),

  onRefresh: (handler) => subscribe('refresh', handler),
  onTraySync: (handler) => subscribe('tray-sync', () => {
    handler();
  }),
  onAddAccount: (handler) => subscribe('add-account', handler),
  onAppAuto: (handler) => subscribe('app-auto', handler),
  onSessionStatus: (handler) =>
    subscribe('session-status', ({ id, status }) => {
      handler(id, status);
    }),
  onSessionExit: (handler) =>
    subscribe('session-exit', ({ id, code }) => {
      handler(id, code);
    }),
  onQuotaChanged: (handler) =>
    subscribe('quota-changed', () => {
      handler();
    }),
  onMenu: (handler) => subscribe('menu', handler),
  onCloseRequested: (handler) => subscribe('close-requested', () => {
      handler();
    }),
};
