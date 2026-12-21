/**
 * A bridge that simulates the backend: for previewing the interface in a plain browser and for
 * tests. In a simulated session, typing `/exhaust`, `/fail` or `/exit` plays those endings.
 *
 * [INPUT]
 * - bridge/mock-data::account, quotaOf, sampleConversations, sampleSnapshot (POS: 模拟桥样例数据)
 * - bridge/mock-types::MockApp, MockBridge, MockControls, MockOptions (POS: 模拟桥类型)
 * - bridge/types::AddAccountEvent, AppAutoEvent, AppSwitchStatus, MenuAction, RefreshEvent, Unsubscribe
 *   (POS: 后端桥接口)
 * - domain/proxy::parseProxyInput (POS: 网络代理规则)
 * - domain/quota::autoPick, familyOf (POS: 额度读取与自动选号)
 * - domain/rotation::autoGroup, groupNames, withAppAutoGroup, GROUP_NAME_MAX (POS: 轮换分组)
 * - domain/types::SessionRequest, SessionStatus (POS: 领域类型)
 * - domain/updateCheck::AgyCliVersion (POS: 更新检查的数据与节奏)
 * [OUTPUT]
 * - createMockBridge: 创建模拟桥及其控制接口
 * [POS] 模拟后端桥。在普通浏览器里预览界面、也供测试使用的模拟后端：账号、Antigravity 使用的账号、
 *       默认代理、桌面应用自动换号、额度刷新、添加账号与会话（输入 /exhaust、/fail、/exit 演示结局）。
 */

import { parseProxyInput } from '../domain/proxy';
import type { SessionRequest, SessionStatus } from '../domain/types';
import type { AgyCliVersion } from '../domain/updateCheck';
import { autoPick, familyOf } from '../domain/quota';
import { GROUP_NAME_MAX, autoGroup, groupNames, withAppAutoGroup } from '../domain/rotation';
import { account, quotaOf, sampleConversations, sampleSnapshot } from './mock-data';
import type { MockApp, MockBridge, MockControls, MockOptions } from './mock-types';
import type {
  AddAccountEvent,
  AppAutoEvent,
  AppSwitchStatus,
  MenuAction,
  RefreshEvent,
  Unsubscribe,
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
  onOutput: (bytes: Uint8Array) => void;
  line: string;
}

class Listeners<A extends unknown[]> {
  private readonly handlers = new Set<(...args: A) => void>();

  add(handler: (...args: A) => void): Unsubscribe {
    this.handlers.add(handler);
    return () => {
      this.handlers.delete(handler);
    };
  }

  emit(...args: A): void {
    this.handlers.forEach((handler) => {
      handler(...args);
    });
  }
}

const encoder = new TextEncoder();
const NEW_ACCOUNT = 'new.user@gmail.com';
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
  const menu = new Listeners<[MenuAction]>();
  const closing = new Listeners<[]>();
  const live = new Map<string, LiveSession>();
  const timers = new Set<ReturnType<typeof setTimeout>>();
  let defaultProxy = '';
  let appAutoRunning = false;
  const controls: MockControls = {
    emitMenu: (action) => {
      menu.emit(action);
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
    getDefaultProxy: () => defaultProxy,
    emitAppAuto: (event) => {
      appAuto.emit(event);
    },
    appAutoRunning: () => appAutoRunning,
  };
  let refreshing = false;
  let addingAccount = false;
  const app = options.app ?? 'closed';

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

  const write = (id: string, text: string) => {
    live.get(id)?.onOutput(encoder.encode(text));
  };

  const end = (id: string, code: number | null) => {
    live.delete(id);
    exits.emit(id, code);
  };

  const runningStatus = (request: SessionRequest, email: string, title = ''): SessionStatus => ({
    mode: autoGroup(request.account) === null ? 'pinned' : 'auto',
    model: request.model,
    account: email,
    state: 'running',
    conversation_id: `conv-${String(sessionCounter)}`,
    title,
    activity: 'idle',
    message: '',
    updated_at: Date.now() / 1000,
  });

  const play = (id: string, session: LiveSession, line: string) => {
    const { request, email } = session;
    const command = line.trim();
    if (command === '/exit') {
      write(id, '\r\n\x1b[2m再见。\x1b[0m\r\n');
      end(id, 0);
    } else if (command === '/fail') {
      status.emit(id, {
        ...runningStatus(request, email, session.title),
        state: 'failed',
        message: '登录的账号与所选账号不一致，已取消启动',
      });
      end(id, 2);
    } else if (command === '/exhaust') {
      status.emit(id, {
        ...runningStatus(request, email, session.title),
        state: 'exhausted',
        message: `${email} 的额度已用完`,
      });
      write(id, '\r\n\x1b[33m额度已用完。\x1b[0m\r\n> ');
    } else {
      if (command !== '' && session.title === '') session.title = command;
      status.emit(id, {
        ...runningStatus(request, email, session.title),
        activity: 'busy',
      });
      later(250, () => {
        if (!live.has(id)) return;
        write(id, `\r\n\x1b[2m（模拟回复）\x1b[0m 收到：${command}\r\n> `);
        status.emit(id, runningStatus(request, email, session.title));
      });
    }
  };

  return {
    controls,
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
    setRotationGroup: (email, group) => {
      // Like the core: spaces collapse, and a name spelled like an existing group joins it.
      const name = group.split(/\s+/).filter(Boolean).join(' ');
      if (name.length > GROUP_NAME_MAX) {
        return Promise.reject(new Error(`分组名最多 ${String(GROUP_NAME_MAX)} 个字，且不能含有特殊字符`));
      }
      const joined = snapshot.accounts.find(
        (item) => item.rotation_group?.toLowerCase() === name.toLowerCase(),
      )?.rotation_group;
      const stored = name === '' ? null : (joined ?? name);
      snapshot = {
        ...snapshot,
        accounts: snapshot.accounts.map((item) =>
          item.email === email ? { ...item, rotation_group: stored } : item,
        ),
      };
      return answer(stored);
    },
    removeAccount: (email) => {
      snapshot = { ...snapshot, accounts: snapshot.accounts.filter((item) => item.email !== email) };
      return answer(undefined);
    },
    openAntigravity: () => answer(undefined),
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
    setDefaultProxy: (proxy) => {
      const parsed = parseProxyInput(proxy);
      if (!parsed.ok) return Promise.reject(new Error(parsed.error));
      defaultProxy = parsed.value;
      return answer(parsed.value);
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
      live.set(id, { request: normalizedRequest, email, title: '', onOutput, line: '' });
      const base = runningStatus(normalizedRequest, '');
      later(0, () => {
        status.emit(id, { ...base, state: 'starting' });
      });
      later(900, () => {
        status.emit(id, { ...base, account: email });
        write(
          id,
          `\x1b[1;36mAntigravity\x1b[0m \x1b[2m(模拟)\x1b[0m\r\n\x1b[2m${request.cwd}\x1b[0m\r\n\r\n` +
            '输入 /exhaust、/fail 或 /exit 可以看到对应的状态。\r\n\r\n> ',
        );
      });
      return answer(id);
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
    runningSessions: () => answer(live.size),
    quit: () => answer(undefined),
    updateTray: () => answer(undefined),
    checkUpdate: () => answer(options.update ?? null),
    prepareUpdate: (info) => answer(info.version),
    applyUpdate: () => answer(undefined),

    onRefresh: (handler) => refresh.add(handler),
    onAddAccount: (handler) => adding.add(handler),
    onAppAuto: (handler) => appAuto.add(handler),
    onSessionStatus: (handler) => status.add(handler),
    onSessionExit: (handler) => exits.add(handler),
    onMenu: (handler) => menu.add(handler),
    onCloseRequested: (handler) => closing.add(handler),
  };
}
