/**
 * [INPUT]
 * - bridge/mock-data::account, quotaOf, sampleSnapshot (POS: 模拟桥样例数据)
 * - bridge/types::AddAccountEvent, Bridge, FileDragEvent, MenuAction, RefreshEvent, Unsubscribe (POS: 后端桥接口)
 * - domain/acp::AcpCommand, AcpEvent, WorkspaceFileItem (POS: ACP 命令与事件)
 * - domain/proxy::parseProxyInput (POS: 网络代理规则)
 * - domain/quota::autoPick, familyOf (POS: 额度读取与自动选号)
 * - domain/types::AccountsSnapshot, AUTO, Health, RecentConversation, SessionRequest (POS: 领域类型)
 * - domain/updateCheck::ReleaseUpdate (POS: 更新检查)
 * [OUTPUT]
 * - createMockBridge / MockOptions / MockControls / MockBridge
 * [POS] 模拟后端桥。在浏览器和 Vitest 中完整模拟 `agy-core acp-session` 事件流与工具交互（支持 /perm、/ask、/exhaust、/fail、/exit）。
 */

import type { AcpCommand, AcpEvent, WorkspaceFileItem } from '../domain/acp';
import { parseProxyInput } from '../domain/proxy';
import { autoPick, familyOf } from '../domain/quota';
import type { AccountsSnapshot, Health, RecentConversation, SessionRequest } from '../domain/types';
import { AUTO } from '../domain/types';
import type { ReleaseUpdate } from '../domain/updateCheck';
import { account, quotaOf, sampleSnapshot } from './mock-data';
import type {
  AddAccountEvent,
  Bridge,
  FileDragEvent,
  MenuAction,
  RefreshEvent,
  Unsubscribe,
} from './types';

export interface MockOptions {
  delay?: number;
  snapshot?: AccountsSnapshot;
  health?: Health;
  homeDirectory?: string;
  conversations?: RecentConversation[];
  update?: ReleaseUpdate | null;
  pickedFiles?: string[] | null;
}

export interface MockControls {
  emitMenu: (action: MenuAction) => void;
  emitFileDrag: (event: FileDragEvent) => void;
  requestClose: () => void;
  sentCommands: Map<string, AcpCommand[]>;
  closed: string[];
  dispose: () => void;
  getDefaultProxy: () => string;
}

interface LiveSession {
  sessionId: string;
  account: string;
  mode: 'auto' | 'pinned';
  model: string;
  thoughtLevel: string;
  permissionMode: string;
  onEvent: (event: AcpEvent) => void;
}

export type MockBridge = Bridge & { controls: MockControls };

const DEFAULT_MODELS = [
  { value: 'gemini-3.8-flash-high', name: 'Gemini 3.8 Flash (High)' },
  { value: 'gemini-4-neon-high', name: 'Gemini 4 Neon (High)' },
  { value: 'claude-sonnet-4-6', name: 'Claude Sonnet 4.6' },
];
const DEFAULT_THOUGHTS = [
  { value: 'low', name: 'Low' },
  { value: 'medium', name: 'Medium' },
  { value: 'high', name: 'High' },
];
const DEFAULT_MODES = [
  { id: 'default', name: 'Ask permissions' },
  { id: 'accept-edits', name: 'Accept edits' },
  { id: 'auto', name: 'Auto' },
  { id: 'plan', name: 'Plan' },
];
const DEFAULT_COMMANDS = [
  { name: 'plan', description: '规划多步骤实现方案' },
  { name: 'compact', description: '压缩当前对话上下文' },
  { name: 'goal', description: '开启端到端自动达成目标模式' },
];
const MOCK_FILES: WorkspaceFileItem[] = [
  { path: 'src/App.tsx', name: 'App.tsx', ext: 'tsx', is_dir: false },
  { path: 'src/state/sessions.ts', name: 'sessions.ts', ext: 'ts', is_dir: false },
  { path: 'package.json', name: 'package.json', ext: 'json', is_dir: false },
];

class Listeners<A extends unknown[]> {
  private readonly handlers = new Set<(...args: A) => void>();

  add(handler: (...args: A) => void): Unsubscribe {
    this.handlers.add(handler);
    return () => {
      this.handlers.delete(handler);
    };
  }

  emit(...args: A): void {
    this.handlers.forEach((handler) => { handler(...args); });
  }
}

const NEW_ACCOUNT = 'new.user@gmail.com';
let sessionCounter = 0;

export function createMockBridge(options: MockOptions = {}): MockBridge {
  const delay = options.delay ?? 0;
  const home = options.homeDirectory ?? '/Users/me';
  let snapshot = options.snapshot ?? sampleSnapshot();
  const refresh = new Listeners<[RefreshEvent]>();
  const adding = new Listeners<[AddAccountEvent]>();
  const fileDrag = new Listeners<[FileDragEvent]>();
  const menu = new Listeners<[MenuAction]>();
  const closing = new Listeners<[]>();
  const live = new Map<string, LiveSession>();
  const timers = new Set<ReturnType<typeof setTimeout>>();
  let defaultProxy = '';
  let refreshing = false;
  let addingAccount = false;

  const controls: MockControls = {
    emitMenu: (action) => { menu.emit(action); },
    emitFileDrag: (event) => { fileDrag.emit(event); },
    requestClose: () => { closing.emit(); },
    sentCommands: new Map(),
    closed: [],
    dispose: () => {
      timers.forEach(clearTimeout);
      timers.clear();
    },
    getDefaultProxy: () => defaultProxy,
  };

  const later = (ms: number, action: () => void) => {
    const timer = setTimeout(() => {
      timers.delete(timer);
      action();
    }, ms);
    timers.add(timer);
  };
  const answer = <T>(value: T): Promise<T> =>
    delay === 0 ? Promise.resolve(value) : new Promise((r) => { later(delay, () => { r(value); }); });

  const emitStatus = (s: LiveSession, state: 'starting' | 'running' | 'switching' | 'exhausted' | 'failed', message = '') => {
    s.onEvent({
      event: 'status',
      state,
      mode: s.mode,
      account: s.account,
      model: s.model,
      thought_level: s.thoughtLevel,
      permission_mode: s.permissionMode,
      session_id: s.sessionId,
      message,
      connection_problem: null,
    });
  };

  const end = (id: string, code: number | null) => {
    const s = live.get(id);
    if (!s) return;
    live.delete(id);
    s.onEvent({ event: 'exit', code });
  };

  const runPrompt = (id: string, s: LiveSession, cmd: Extract<AcpCommand, { cmd: 'prompt' }>) => {
    const trimmed = cmd.text.trim();
    if (trimmed === '/exit') { end(id, 0); return; }
    if (trimmed === '/fail') {
      emitStatus(s, 'failed', '登录的账号与所选账号不一致，已取消启动');
      end(id, 2); return;
    }
    if (trimmed === '/exhaust') { emitStatus(s, 'exhausted', `${s.account} 的额度已用完`); return; }
    s.onEvent({ event: 'turn_start', session_id: s.sessionId, turn_id: cmd.turn_id, auto_continued: false });
    if (trimmed === '/perm') {
      s.onEvent({
        event: 'permission_request',
        request_id: `perm-${cmd.turn_id}`,
        session_id: s.sessionId,
        tool_call: { toolCallId: 'tc-perm', title: '执行构建命令 pnpm test', kind: 'execute' },
        options: [
          { optionId: 'allow-once', name: '允许本次' },
          { optionId: 'reject', name: '拒绝' },
        ],
      });
      return;
    }
    if (trimmed === '/ask') {
      s.onEvent({
        event: 'elicitation_request',
        request_id: `elic-${cmd.turn_id}`,
        session_id: s.sessionId,
        elicitation_id: 'el-1',
        message: '请选择部署目标环境',
        schema: {
          type: 'object',
          required: ['env'],
          properties: { env: { type: 'string', title: '目标环境', enum: ['staging', 'production'] } },
        },
        tool_call_id: 'tc-ask',
      });
      return;
    }
    later(120, () => {
      if (!live.has(id)) return;
      if (trimmed) {
        s.onEvent({ event: 'update', update: { sessionUpdate: 'session_info_update', title: trimmed.slice(0, 32) } });
      }
      s.onEvent({ event: 'update', update: { sessionUpdate: 'agent_thought_chunk', content: { type: 'text', text: '正在分析上下文与需求…' } } });
      s.onEvent({
        event: 'update',
        update: {
          sessionUpdate: 'tool_call',
          toolCallId: 'tc-1',
          title: '编辑 README.md',
          status: 'completed',
          content: [{ type: 'diff', path: 'README.md', oldText: 'old', newText: 'new' }],
        },
      });
      s.onEvent({ event: 'update', update: { sessionUpdate: 'agent_message_chunk', content: { type: 'text', text: `（模拟回复）收到：**${trimmed || '附件消息'}**` } } });
      s.onEvent({ event: 'update', update: { sessionUpdate: 'usage_update', used: 2450, size: 200000 } });
      s.onEvent({ event: 'turn_done', session_id: s.sessionId, turn_id: cmd.turn_id, stop_reason: 'end_turn', suppress_quota_chunks: 0 });
    });
  };

  return {
    controls,
    health: () => answer(options.health ?? { agy_installed: true, hook_problem: null }),
    installHook: () => answer({ changed: true }),
    accounts: () => answer(structuredClone(snapshot)),
    conversations: () =>
      answer(
        options.conversations ?? [
          { conversation_id: 'conv-recent-1', title: '重构会话认证与自动重试链路', cwd: `${home}/projects/demo`, updated_at: Date.now() / 1000 - 1800 },
          { conversation_id: 'conv-recent-2', title: '排查接口超时与连接池泄漏', cwd: `${home}/projects/api-gateway`, updated_at: Date.now() / 1000 - 7200 },
        ],
      ),
    setRotation: (email, enabled) => {
      snapshot = { ...snapshot, accounts: snapshot.accounts.map((i) => (i.email === email ? { ...i, in_rotation: enabled } : i)) };
      return answer(undefined);
    },
    removeAccount: (email) => {
      snapshot = { ...snapshot, accounts: snapshot.accounts.filter((i) => i.email !== email) };
      return answer(undefined);
    },
    defaultDirectory: () => answer(home),
    pickDirectory: () => answer(`${home}/projects/picked-folder`),
    pickFiles: () => answer(options.pickedFiles ?? null),
    openUrl: () => answer(undefined),
    setDefaultProxy: (proxy) => {
      const parsed = parseProxyInput(proxy);
      if (!parsed.ok) return Promise.reject(new Error(parsed.error));
      defaultProxy = parsed.value;
      return answer(parsed.value);
    },
    startRefresh: (_force, email) => {
      if (refreshing) return answer(false);
      refreshing = true;
      const targets = email ? snapshot.accounts.filter((i) => i.email === email) : snapshot.accounts;
      targets.forEach((item, idx) => { later(100 * (idx + 1), () => { refresh.emit({ event: 'progress', position: idx + 1, total: targets.length, email: item.email }); }); });
      later(100 * (targets.length + 1), () => {
        refreshing = false;
        refresh.emit({ event: 'done' });
        refresh.emit({ event: 'exit', code: 0 });
      });
      return answer(true);
    },
    startAddAccount: () => {
      if (addingAccount) return Promise.reject(new Error('已有一个添加账号的流程正在进行'));
      addingAccount = true;
      later(200, () => { adding.emit({ event: 'url', url: 'https://accounts.google.com/o/oauth2/auth?mock=1', expires_in: 60 }); });
      return answer(undefined);
    },
    submitAuthCode: (code) => {
      if (!addingAccount) return Promise.reject(new Error('添加账号的流程已经结束，请重新开始'));
      later(200, () => {
        addingAccount = false;
        if (code.trim() === 'bad') adding.emit({ event: 'error', message: '授权没有完成，请重新添加' });
        else {
          snapshot = { ...snapshot, accounts: [...snapshot.accounts, account(NEW_ACCOUNT, { quota: quotaOf({ gw: 100, g5: 100, cw: 100, c5: 100 }) })] };
          adding.emit({ event: 'added', email: NEW_ACCOUNT, is_new: true, auth_method: 'consumer' });
        }
        adding.emit({ event: 'exit', code: 0 });
      });
      return answer(undefined);
    },
    cancelAddAccount: () => {
      if (addingAccount) {
        addingAccount = false;
        later(40, () => {
          adding.emit({ event: 'cancelled' });
          adding.emit({ event: 'exit', code: 130 });
        });
      }
      return answer(undefined);
    },
    createSession: async (request: SessionRequest, onEvent) => {
      if (request.cwd === '/missing') return Promise.reject(new Error('找不到工作目录'));
      const parsed = parseProxyInput(request.proxy ?? '');
      if (!parsed.ok) return Promise.reject(new Error(parsed.error));
      sessionCounter += 1;
      const id = `mock-${String(sessionCounter)}`;
      const email =
        request.account === AUTO
          ? (autoPick(snapshot.accounts, familyOf(request.model), Date.now(), request.model)?.email ?? 'alice@gmail.com')
          : request.account;
      const s: LiveSession = {
        sessionId: request.load_id || request.resume_id || `conv-${String(sessionCounter)}`,
        account: email,
        mode: request.account === AUTO ? 'auto' : 'pinned',
        model: request.model || 'gemini-3.8-flash-high',
        thoughtLevel: request.thought_level || 'high',
        permissionMode: request.mode || 'default',
        onEvent,
      };
      live.set(id, s);
      later(0, () => { emitStatus(s, 'starting'); });
      later(150, () => {
        if (!live.has(id)) return;
        if (request.load_id) {
          onEvent({ event: 'replay_start', session_id: s.sessionId });
          onEvent({ event: 'update', update: { sessionUpdate: 'user_message_chunk', content: { type: 'text', text: '之前的需求是什么？' } } });
          onEvent({ event: 'update', update: { sessionUpdate: 'agent_message_chunk', content: { type: 'text', text: '已完成首轮分析，请继续指令。' } } });
          onEvent({ event: 'replay_done', session_id: s.sessionId });
        }
        onEvent({
          event: 'ready',
          session_id: s.sessionId,
          account: s.account,
          mode: s.mode,
          model: s.model,
          thought_level: s.thoughtLevel,
          permission_mode: s.permissionMode,
          available_models: DEFAULT_MODELS,
          thought_levels: DEFAULT_THOUGHTS,
          available_modes: DEFAULT_MODES,
          resumed: Boolean(request.resume_id),
          loaded: Boolean(request.load_id),
        });
        onEvent({ event: 'update', update: { sessionUpdate: 'available_commands_update', availableCommands: DEFAULT_COMMANDS } });
        emitStatus(s, 'running');
      });
      return answer(id);
    },
    sendAcpCommand: (id, cmd) => {
      controls.sentCommands.set(id, [...(controls.sentCommands.get(id) ?? []), cmd]);
      const s = live.get(id);
      if (!s) return Promise.reject(new Error('会话已结束'));
      if (cmd.cmd === 'prompt') runPrompt(id, s, cmd);
      else if (cmd.cmd === 'cancel') s.onEvent({ event: 'turn_done', session_id: s.sessionId, turn_id: 'cancelled', stop_reason: 'cancelled', suppress_quota_chunks: 0 });
      else if (cmd.cmd === 'set_config') {
        if (cmd.config_id === 'model') s.model = cmd.value;
        else if (cmd.config_id === 'thought_level') s.thoughtLevel = cmd.value;
        else s.permissionMode = cmd.value;
        emitStatus(s, 'running');
      } else if (cmd.cmd === 'set_mode') {
        s.mode = cmd.mode;
        emitStatus(s, 'running');
      } else if (cmd.cmd === 'switch_account') {
        s.account = cmd.account === AUTO ? 'bob.work@gmail.com' : cmd.account;
        emitStatus(s, 'running');
      } else if (cmd.cmd === 'permission_reply' || cmd.cmd === 'elicitation_reply') {
        s.onEvent({ event: 'update', update: { sessionUpdate: 'agent_message_chunk', content: { type: 'text', text: '已确认并继续完成操作。' } } });
        s.onEvent({ event: 'turn_done', session_id: s.sessionId, turn_id: String(cmd.request_id), stop_reason: 'end_turn', suppress_quota_chunks: 0 });
      } else if (cmd.cmd === 'list_files') {
        const q = cmd.query.trim().toLowerCase();
        s.onEvent({ event: 'workspace_files', request_id: cmd.request_id, query: cmd.query, files: MOCK_FILES.filter((f) => !q || f.path.toLowerCase().includes(q)) });
      } else end(id, 0);
      return answer(undefined);
    },
    closeSession: (id) => {
      controls.closed.push(id);
      later(20, () => { end(id, null); });
    },
    runningSessions: () => answer(live.size),
    notifyDesktop: () => undefined,
    readImagePreview: (path) => answer(`data:image/png;base64,iVBORw0KGgo=${btoa(path).slice(0, 8)}`),
    quit: () => answer(undefined),
    requestQuit: () => answer(undefined),
    updateTray: () => answer(undefined),
    showMain: () => answer(undefined),
    checkUpdate: () => answer(options.update ?? null),
    prepareUpdate: (info) => answer(info.version),
    applyUpdate: () => answer(undefined),
    onRefresh: (h) => refresh.add(h),
    onAddAccount: (h) => adding.add(h),
    onFileDrag: (h) => fileDrag.add(h),
    onMenu: (h) => menu.add(h),
    onCloseRequested: (h) => closing.add(h),
  };
}
