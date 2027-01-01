/**
 * A bridge that simulates the backend: for previewing the interface in a plain browser and for
 * tests. In a simulated session, typing `/exhaust`, `/fail` or `/exit` plays those endings, and
 * each message adds to the context.
 *
 * [INPUT]
 * - bridge/mock-account-edits::createMockAccountEdits (POS: 模拟桥的账号编辑部分)
 * - bridge/mock-data::account, quotaOf, sampleConversations, sampleSnapshot (POS: 模拟桥样例数据)
 * - bridge/mock-listeners::Listeners (POS: 模拟桥的事件订阅)
 * - bridge/mock-proxy::createMockProxy (POS: 模拟桥的代理部分)
 * - bridge/mock-setup::createMockSetup (POS: 模拟桥的终端部分)
 * - bridge/mock-types::MockApp, MockBridge, MockControls, MockOptions (POS: 模拟桥类型)
 * - bridge/mock-usage::createMockUsage (POS: 模拟桥的用量部分)
 * - bridge/types::AddAccountEvent, AppAutoEvent, AppSwitchStatus, ClipboardContent, MenuAction, RefreshEvent
 *   (POS: 后端桥接口)
 * - domain/proxy::parseProxyInput (POS: 网络代理规则)
 * - domain/quota::autoPick, familyOf (POS: 额度读取与自动选号)
 * - domain/rotation::autoGroup, groupNames, withAppAutoGroup (POS: 轮换分组)
 * - domain/types::SessionRequest, SessionStatus (POS: 领域类型)
 * - domain/updateCheck::AgyCliVersion (POS: 更新检查的数据与节奏)
 * [OUTPUT]
 * - createMockBridge: 创建模拟桥及其控制接口
 * [POS] 模拟后端桥。在普通浏览器里预览界面、也供测试使用的模拟后端：账号、Antigravity 使用的账号、
 *       桌面应用自动换号、额度刷新、添加账号与会话（输入 /exhaust、/fail、/exit 演示结局，每发一条消息上下文涨一截），
 *       账号的分组、权重与别名交给 mock-account-edits，终端命令与迁移交给 mock-setup，网络代理交给 mock-proxy，
 *       用量统计交给 mock-usage，系统剪贴板内容保存在模拟桥里供终端粘贴测试使用。
 */

import { parseProxyInput } from '../domain/proxy';
import type { SessionRequest, SessionState, SessionStatus } from '../domain/types';
import type { AgyCliVersion } from '../domain/updateCheck';
import { autoPick, familyOf } from '../domain/quota';
import { autoGroup, groupNames, withAppAutoGroup } from '../domain/rotation';
import { createMockAccountEdits } from './mock-account-edits';
import { account, quotaOf, sampleConversations, sampleSnapshot } from './mock-data';
import { Listeners } from './mock-listeners';
import { createMockProxy } from './mock-proxy';
import { createMockSetup } from './mock-setup';
import type { MockApp, MockBridge, MockControls, MockOptions } from './mock-types';
import { createMockUsage } from './mock-usage';
import type {
  AddAccountEvent,
  AppAutoEvent,
  AppSwitchStatus,
  ClipboardContent,
  MenuAction,
  RefreshEvent,
} from './types';

const APP_SWITCHED: Record<MockApp, AppSwitchStatus> = {
  closed: 'switched',
  live: 'live',
  reopen: 'reopened',
};

interface LiveSession {
  request: SessionRequest;
  email: string;
  title: string;
  /** Prompt tokens the simulated conversation has used. */
  used: number;
  onOutput: (bytes: Uint8Array) => void;
  line: string;
  /** The newest status reported for it, so a reloaded window can restore it. */
  lastStatus?: SessionStatus;
}

const encoder = new TextEncoder();
const NEW_ACCOUNT = 'new.user@gmail.com';
/** A simulated message adds about a fifth of the length agy compacts a conversation at. */
const TOKENS_PER_MESSAGE = 96_000;
const COMPACTS_AT = 512_000;
const MODEL_WINDOW = 1_048_576;
const SAMPLE_AGY_VERSION: AgyCliVersion = {
  agy_installed: true,
  installed_version: '1.5.25',
  latest_version: '1.5.25',
  auto_update_enabled: true,
  update_available: false,
};
/** Session ids stay unique across bridges, as the real backend's do. */
let sessionCounter = 0;

export function createMockBridge(options: MockOptions = {}): MockBridge {
  const delay = options.delay ?? 0;
  const home = options.homeDirectory ?? '/Users/me';
  let snapshot = options.snapshot ?? sampleSnapshot();
  const refresh = new Listeners<[RefreshEvent]>();
  const adding = new Listeners<[AddAccountEvent]>();
  const appAuto = new Listeners<[AppAutoEvent]>();
  const status = new Listeners<[string, SessionStatus]>();
  const exits = new Listeners<[string, number | null]>();
  const quotaChanged = new Listeners<[]>();
  const menu = new Listeners<[MenuAction]>();
  const closing = new Listeners<[]>();
  const live = new Map<string, LiveSession>();
  const timers = new Set<ReturnType<typeof setTimeout>>();
  const later = (ms: number, action: () => void) => {
    const timer = setTimeout(() => {
      timers.delete(timer);
      action();
    }, ms);
    timers.add(timer);
  };
  const answer = <T>(value: T): Promise<T> =>
    delay === 0
      ? Promise.resolve(value)
      : new Promise((resolve) => {
          later(delay, () => {
            resolve(value);
          });
        });

  const setup = createMockSetup(options, answer);
  const proxy = createMockProxy(options, answer);
  let appAutoRunning = false;
  let clipboard: ClipboardContent = options.clipboard ?? { kind: 'empty' };
  const controls: MockControls = {
    emitMenu: (action) => {
      menu.emit(action);
    },
    emitQuotaChanged: () => {
      quotaChanged.emit();
    },
    requestClose: () => {
      closing.emit();
    },
    typed: new Map(),
    closed: [],
    dispose: () => {
      timers.forEach(clearTimeout);
      timers.clear();
    },
    emitAppAuto: (event) => {
      appAuto.emit(event);
    },
    appAutoRunning: () => appAutoRunning,
    clipboard: () => clipboard,
    ...setup.controls,
    ...proxy.controls,
  };
  let refreshing = false;
  let addingAccount = false;
  const app = options.app ?? 'closed';

  const write = (id: string, text: string) => {
    live.get(id)?.onOutput(encoder.encode(text));
  };

  const end = (id: string, code: number | null) => {
    live.delete(id);
    exits.emit(id, code);
  };

  const emitStatus = (id: string, next: SessionStatus) => {
    const session = live.get(id);
    if (session) session.lastStatus = next;
    status.emit(id, next);
  };

  /** Like the core's: only a running session reports the prompt tokens it has used. */
  const statusOf = (session: LiveSession, state: SessionState = 'running', message = ''): SessionStatus => ({
    mode: autoGroup(session.request.account) === null ? 'pinned' : 'auto',
    model: session.request.model,
    account: session.email,
    state,
    conversation_id: `conv-${String(sessionCounter)}`,
    title: session.title,
    activity: 'idle',
    ...(state === 'running' && session.used > 0
      ? { context: { used: session.used, compacts_at: COMPACTS_AT, window: MODEL_WINDOW } }
      : {}),
    message,
    updated_at: Date.now() / 1000,
  });

  const play = (id: string, session: LiveSession, line: string) => {
    const command = line.trim();
    if (command === '/exit') {
      write(id, '\r\n\x1b[2m再见。\x1b[0m\r\n');
      end(id, 0);
    } else if (command === '/fail') {
      emitStatus(id, statusOf(session, 'failed', '登录的账号与所选账号不一致，已取消启动'));
      end(id, 2);
    } else if (command === '/exhaust') {
      emitStatus(id, statusOf(session, 'exhausted', `${session.email} 的额度已用完`));
      write(id, '\r\n\x1b[33m额度已用完。\x1b[0m\r\n> ');
    } else {
      if (command !== '' && session.title === '') session.title = command;
      if (command !== '') session.used += TOKENS_PER_MESSAGE;
      emitStatus(id, { ...statusOf(session), activity: 'working' });
      later(250, () => {
        if (!live.has(id)) return;
        write(id, `\r\n\x1b[2m（模拟回复）\x1b[0m 收到：${command}\r\n> `);
        emitStatus(id, statusOf(session));
      });
    }
  };

  return {
    controls,
    ...setup.bridge,
    ...proxy.bridge,
    ...createMockUsage(options, answer),
    ...createMockAccountEdits(
      () => snapshot,
      (next) => {
        snapshot = next;
      },
      answer,
    ),
    health: () =>
      answer(options.health ?? { agy_installed: true, agy_path: `${home}/.local/bin/agy`, hook_problem: null }),
    agyVersion: () => answer(options.agyVersion ?? SAMPLE_AGY_VERSION),
    installHook: () => answer(undefined),
    accounts: () => {
      const current = structuredClone(snapshot);
      // Like the core: the app's group counts only while it still has an account.
      if (current.app_auto_group !== undefined && !groupNames(current.accounts).includes(current.app_auto_group)) {
        delete current.app_auto_group;
      }
      return answer(current);
    },
    conversations: () => answer(options.conversations ?? sampleConversations(home)),
    conversationModel: (id) => answer(options.conversationModels?.[id] ?? ''),
    removeAccount: (email) => {
      snapshot = { ...snapshot, accounts: snapshot.accounts.filter((item) => item.email !== email) };
      return answer(undefined);
    },
    switchApp: (email, quitRunning) => {
      if (snapshot.app_email === undefined) {
        return Promise.reject(new Error('Antigravity 还没有登录账号，请先在 Antigravity 里登录一次'));
      }
      if (snapshot.app_email === email) return answer('unchanged');
      if (app === 'reopen' && !quitRunning) return answer('needs_quit');
      snapshot = { ...snapshot, app_email: email };
      return answer(APP_SWITCHED[app]);
    },
    setAppAutoGroup: (group) => {
      const name = group.split(/\s+/).filter(Boolean).join(' ');
      const existing = groupNames(snapshot.accounts).find(
        (item) => item.toLowerCase() === name.toLowerCase(),
      );
      if (name !== '' && existing === undefined) {
        return Promise.reject(new Error(`没有名为「${name}」的分组`));
      }
      snapshot = withAppAutoGroup(snapshot, existing ?? null);
      return answer(existing ?? null);
    },
    startAppAuto: () => {
      appAutoRunning = true;
      return answer(undefined);
    },
    stopAppAuto: () => {
      if (appAutoRunning) {
        appAutoRunning = false;
        later(10, () => {
          appAuto.emit({ event: 'exit', code: 143 });
        });
      }
      return answer(undefined);
    },
    defaultDirectory: () => answer(home),
    pickDirectory: () => answer(`${home}/projects/picked-folder`),
    openUrl: () => answer(undefined),
    clipboardRead: () => answer(clipboard),
    clipboardWrite: (text) => {
      clipboard = { kind: 'text', text };
      return answer(undefined);
    },

    startRefresh: (_force, email) => {
      if (refreshing) return answer(undefined);
      refreshing = true;
      const targets = email
        ? snapshot.accounts.filter((item) => item.email === email)
        : snapshot.accounts;
      const total = targets.length;
      targets.forEach((item, index) => {
        later(120 * (index + 1), () => {
          refresh.emit({ event: 'progress', position: index + 1, total, email: item.email });
        });
      });
      later(120 * (total + 1), () => {
        refreshing = false;
        refresh.emit({ event: 'done' });
        refresh.emit({ event: 'exit', code: 0 });
      });
      return answer(undefined);
    },
    startAddAccount: () => {
      if (addingAccount) return Promise.reject(new Error('已有一个添加账号的流程正在进行'));
      addingAccount = true;
      later(400, () => {
        adding.emit({ event: 'url', url: 'https://accounts.google.com/o/oauth2/auth?mock=1', expires_in: 60 });
      });
      return answer(undefined);
    },
    submitAuthCode: (code) => {
      if (!addingAccount) return Promise.reject(new Error('添加账号的流程已经结束，请重新开始'));
      later(300, () => {
        addingAccount = false;
        if (code.trim() === 'bad') {
          adding.emit({ event: 'error', message: '授权没有完成，请重新添加' });
        } else {
          snapshot = {
            ...snapshot,
            accounts: [
              ...snapshot.accounts,
              account(NEW_ACCOUNT, { quota: quotaOf({ gw: 100, g5: 100, cw: 100, c5: 100 }) }),
            ],
          };
          adding.emit({ event: 'added', email: NEW_ACCOUNT, is_new: true, auth_method: 'consumer' });
        }
        adding.emit({ event: 'exit', code: 0 });
      });
      return answer(undefined);
    },
    cancelAddAccount: () => {
      if (addingAccount) {
        addingAccount = false;
        later(50, () => {
          adding.emit({ event: 'cancelled' });
          adding.emit({ event: 'exit', code: 130 });
        });
      }
      return answer(undefined);
    },

    createSession: async (request, onOutput) => {
      if (request.cwd === '/missing') return Promise.reject(new Error('找不到工作目录'));
      const parsedProxy = parseProxyInput(request.proxy);
      if (!parsedProxy.ok) return Promise.reject(new Error(parsedProxy.error));
      const normalizedRequest = { ...request, proxy: parsedProxy.value };
      sessionCounter += 1;
      const id = `mock-${String(sessionCounter)}`;
      const group = autoGroup(normalizedRequest.account);
      const email =
        group === null
          ? normalizedRequest.account
          : (autoPick(
              snapshot.accounts,
              group,
              familyOf(normalizedRequest.model),
              Date.now(),
              normalizedRequest.model,
            )?.email ?? '');
      const session: LiveSession = {
        request: normalizedRequest,
        email,
        title: '',
        used: 0,
        onOutput,
        line: '',
      };
      live.set(id, session);
      const base = statusOf({ ...session, email: '' });
      later(0, () => {
        emitStatus(id, { ...base, state: 'starting' });
      });
      later(900, () => {
        emitStatus(id, { ...base, account: email });
        write(
          id,
          `\x1b[1;36mAntigravity\x1b[0m \x1b[2m(模拟)\x1b[0m\r\n\x1b[2m${request.cwd}\x1b[0m\r\n\r\n` +
            '输入 /exhaust、/fail 或 /exit 可以看到对应的状态；每发一条消息，上下文就涨一截。\r\n\r\n> ',
        );
      });
      return answer(id);
    },
    liveSessionIds: () => answer([...live.keys()]),
    attachSession: (id, onOutput) => {
      const session = live.get(id);
      if (!session) return answer(null);
      session.onOutput = onOutput;
      return answer({ status: session.lastStatus ?? statusOf(session) });
    },
    swapSession: (id, account) => {
      const session = live.get(id);
      if (!session) return Promise.reject(new Error('会话已经结束，无法换号'));
      if (account !== session.email) {
        emitStatus(id, { ...statusOf(session), state: 'switching' });
        session.email = account;
        later(20, () => {
          if (!live.has(id)) return;
          emitStatus(id, statusOf(session));
          write(id, `\r\n\x1b[2m已切换到 ${account}\x1b[0m\r\n`);
        });
      }
      return answer(undefined);
    },
    writeSession: (id, data) => {
      controls.typed.set(id, [...(controls.typed.get(id) ?? []), data]);
      const session = live.get(id);
      if (!session) return;
      for (const char of data) {
        if (char === '\r') {
          const line = session.line;
          session.line = '';
          play(id, session, line);
        } else {
          write(id, char);
          session.line += char;
        }
      }
    },
    resizeSession: () => undefined,
    closeSession: (id) => {
      controls.closed.push(id);
      later(30, () => {
        end(id, null);
      });
    },
    deleteSession: (id) => {
      controls.closed.push(id);
      later(30, () => {
        end(id, null);
      });
      return answer(undefined);
    },
    runningSessions: () => answer(live.size),
    quit: () => answer(undefined),
    requestQuit: () => {
      controls.emitMenu('quit');
      return answer(undefined);
    },
    updateTray: () => answer(undefined),
    checkUpdate: () => answer(options.update ?? null),
    prepareUpdate: (info) => answer(info.version),
    applyUpdate: () => answer(undefined),

    onRefresh: (handler) => refresh.add(handler),
    onAddAccount: (handler) => adding.add(handler),
    onAppAuto: (handler) => appAuto.add(handler),
    onSessionStatus: (handler) => status.add(handler),
    onSessionExit: (handler) => exits.add(handler),
    onQuotaChanged: (handler) => quotaChanged.add(handler),
    onMenu: (handler) => menu.add(handler),
    onCloseRequested: (handler) => closing.add(handler),
  };
}
