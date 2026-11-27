/**
 * [INPUT]
 * - bridge/types (POS: 后端桥接口与事件类型)
 * - domain/acp::AcpCommand, AcpEvent (POS: ACP 命令与事件类型)
 * - domain/types::AccountsSnapshot, Health, RecentConversation (POS: 领域类型)
 * - domain/updateCheck::ReleaseUpdate (POS: 更新检查)
 * [OUTPUT]
 * - createTauriBridge: 连接真实 Rust 后端的桥实例
 * [POS] Tauri 后端桥。通过 invoke、Channel 和 listen 与 Rust 后端通信，是应用在窗口里运行时的唯一后端实现。
 */

import { Channel, invoke } from '@tauri-apps/api/core';
import { listen } from '@tauri-apps/api/event';
import { open } from '@tauri-apps/plugin-dialog';
import { openUrl } from '@tauri-apps/plugin-opener';
import type { AcpCommand, AcpEvent } from '../domain/acp';
import type { AccountsSnapshot, Health, RecentConversation } from '../domain/types';
import type { ReleaseUpdate } from '../domain/updateCheck';
import type {
  AddAccountEvent,
  Bridge,
  FileDragEvent,
  MenuAction,
  RefreshEvent,
  TraySummary,
  Unsubscribe,
} from './types';

interface Commands {
  health: { args: undefined; result: Health };
  install_hook: { args: undefined; result: { changed: boolean } };
  accounts: { args: undefined; result: AccountsSnapshot };
  conversations: { args: { limit?: number }; result: { conversations: RecentConversation[] } };
  set_rotation: { args: { email: string; inRotation: boolean }; result: undefined };
  remove_account: { args: { email: string }; result: undefined };
  default_directory: { args: undefined; result: string };
  set_default_proxy: { args: { proxy: string }; result: string };
  start_refresh: { args: { force: boolean; email?: string }; result: boolean };
  start_add_account: { args: undefined; result: undefined };
  submit_auth_code: { args: { code: string }; result: undefined };
  cancel_add_account: { args: undefined; result: undefined };
  create_session: {
    args: {
      request: {
        account: string;
        model: string | null;
        mode: string | null;
        thoughtLevel: string | null;
        cwd: string;
        loadId: string | null;
        resumeId: string | null;
        proxyUrl: string | null;
      };
      onEvent: Channel<AcpEvent>;
    };
    result: string;
  };
  send_acp_command: { args: { id: string; command: AcpCommand }; result: undefined };
  close_session: { args: { id: string }; result: undefined };
  running_sessions: { args: undefined; result: number };
  notify_desktop: { args: { title: string; body: string }; result: undefined };
  read_image_preview: { args: { path: string }; result: string };
  quit_app: { args: undefined; result: undefined };
  request_quit: { args: undefined; result: undefined };
  update_tray: { args: { summary: TraySummary }; result: undefined };
  show_main: { args: undefined; result: undefined };
  check_update: { args: undefined; result: ReleaseUpdate | null };
  prepare_update: { args: { info: ReleaseUpdate }; result: string };
  apply_update: { args: undefined; result: undefined };
}

type CommandName = keyof Commands;

function call<K extends CommandName>(
  command: K,
  ...args: Commands[K]['args'] extends undefined ? [] : [Commands[K]['args']]
): Promise<Commands[K]['result']> {
  return invoke<Commands[K]['result']>(command, args[0]).catch((reason: unknown) => {
    throw new Error(typeof reason === 'string' ? reason : '操作没有成功，请再试一次');
  });
}

type EventPayloads = {
  refresh: RefreshEvent;
  'add-account': AddAccountEvent;
  'file-drag': FileDragEvent;
  'tray-sync': unknown;
  menu: MenuAction;
  'close-requested': unknown;
};

function subscribe<K extends keyof EventPayloads>(
  event: K,
  handler: (payload: EventPayloads[K]) => void,
): Unsubscribe {
  let cancelled = false;
  let detach: Unsubscribe | undefined;
  void listen<EventPayloads[K]>(event, (received) => {
    handler(received.payload);
  }).then((unlisten) => {
    if (cancelled) unlisten();
    else detach = unlisten;
  });
  return () => {
    cancelled = true;
    detach?.();
  };
}

function ignore(): undefined {
  return undefined;
}

export function createTauriBridge(): Bridge {
  return {
    health: () => call('health'),
    installHook: () => call('install_hook'),
    accounts: () => call('accounts'),
    conversations: (limit) => call('conversations', { limit }).then((res) => res.conversations),
    setRotation: (email, inRotation) => call('set_rotation', { email, inRotation }),
    removeAccount: (email) => call('remove_account', { email }),
    defaultDirectory: () => call('default_directory'),
    pickDirectory: (defaultPath) => open({ directory: true, defaultPath }),
    pickFiles: (defaultPath) => open({ multiple: true, defaultPath }),
    openUrl: (url) => openUrl(url),
    setDefaultProxy: (proxy) => call('set_default_proxy', { proxy }),

    startRefresh: (force, email) => call('start_refresh', { force, email }),
    startAddAccount: () => call('start_add_account'),
    submitAuthCode: (code) => call('submit_auth_code', { code }),
    cancelAddAccount: () => call('cancel_add_account'),

    createSession: (request, onEvent) => {
      const channel = new Channel<AcpEvent>();
      channel.onmessage = onEvent;
      return call('create_session', {
        request: {
          account: request.account,
          model: request.model || null,
          mode: request.mode || null,
          thoughtLevel: request.thought_level || null,
          cwd: request.cwd,
          loadId: request.load_id || null,
          resumeId: request.resume_id || null,
          proxyUrl: request.proxy ?? null,
        },
        onEvent: channel,
      });
    },
    sendAcpCommand: (id, command) => call('send_acp_command', { id, command }),
    closeSession: (id) => {
      void call('close_session', { id }).catch(ignore);
    },
    runningSessions: () => call('running_sessions'),
    notifyDesktop: (title, body) => {
      void call('notify_desktop', { title, body }).catch(ignore);
    },
    readImagePreview: (path) => call('read_image_preview', { path }),
    quit: () => call('quit_app'),
    requestQuit: () => call('request_quit'),
    updateTray: (summary) => call('update_tray', { summary }),
    showMain: () => call('show_main'),
    checkUpdate: () => call('check_update'),
    prepareUpdate: (info) => call('prepare_update', { info }),
    applyUpdate: () => call('apply_update'),

    onRefresh: (handler) => subscribe('refresh', handler),
    onAddAccount: (handler) => subscribe('add-account', handler),
    onFileDrag: (handler) => subscribe('file-drag', handler),
    onTraySync: (handler) => subscribe('tray-sync', handler),
    onMenu: (handler) => subscribe('menu', handler),
    onCloseRequested: (handler) => subscribe('close-requested', handler),
  };
}

export const tauriBridge = createTauriBridge();
